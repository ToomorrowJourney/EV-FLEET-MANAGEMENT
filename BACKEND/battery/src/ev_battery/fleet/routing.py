"""Server-only routing providers. Google responses exist in memory for preview."""

from collections import deque
from decimal import Decimal, ROUND_CEILING
import os
import re
from threading import Lock
from time import monotonic, sleep

import httpx
from pydantic import ValidationError

from ..config import cfg, utcnow
from .schemas import ChargePoint, Leg, PlaceOption, Route

PLACES_URL = "https://places.googleapis.com/v1/places:autocomplete"
ROUTES_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
PLACE_FIELDS = "suggestions.placePrediction.placeId,suggestions.placePrediction.text.text"
ROUTE_FIELDS = "routes.distanceMeters,routes.duration,routes.legs.distanceMeters,routes.legs.duration"
DEMO_PLACES = {
    "demo-pickup": "Kho nhận hàng mô phỏng",
    "demo-delivery": "Điểm giao hàng mô phỏng",
}
DEMO_LEGS = {
    None: [(45000, 3600)],
    "demo-charge-near": [(20000, 1800), (90000, 4200)],
    "demo-charge-far": [(70000, 4200), (20000, 1500)],
}


class RoutingFailure(Exception):
    def __init__(self, code, status=503):
        super().__init__(code)
        self.code = code
        self.status = status


class RequestBudget:
    def __init__(self):
        self.requests = deque()
        self.lock = Lock()

    def consume(self, limit):
        with self.lock:
            now = monotonic()
            while self.requests and self.requests[0] <= now - 60:
                self.requests.popleft()
            if len(self.requests) >= limit:
                raise RoutingFailure("ROUTING_RATE_LIMIT", 429)
            self.requests.append(now)


google_budget = RequestBudget()


def duration_seconds(value: str) -> int:
    if not isinstance(value, str) or not re.fullmatch(r"\d{1,8}(?:\.\d{1,9})?s", value):
        raise ValueError("Invalid provider duration")
    return int(Decimal(value[:-1]).to_integral_value(rounding=ROUND_CEILING))


class MockRoutingProvider:
    def autocomplete(self, query):
        return [PlaceOption(place_id=place_id, display_text=name)
                for place_id, name in DEMO_PLACES.items() if query.casefold() in name.casefold()]

    def route(self, pickup, delivery, charger: ChargePoint | None):
        station = charger.charging_point_id if charger else None
        if (pickup, delivery) != ("demo-pickup", "demo-delivery") or station not in DEMO_LEGS:
            raise RoutingFailure("NO_ROUTE", 422)
        legs = [Leg(distance_m=m, duration_s=s) for m, s in DEMO_LEGS[station]]
        return Route(provider="mock", calculated_at=utcnow(), legs=legs,
                     distance_m=sum(item.distance_m for item in legs), duration_s=sum(item.duration_s for item in legs))


class GoogleRoutingProvider:
    def __init__(self, key, limit=30, transport=None, budget=google_budget):
        self.key = key
        self.limit = limit
        self.transport = transport
        self.budget = budget

    def request(self, url, fields, payload):
        if not self.key:
            raise RoutingFailure("GOOGLE_KEY_REQUIRED")
        headers = {"X-Goog-Api-Key": self.key, "X-Goog-FieldMask": fields}
        with httpx.Client(timeout=httpx.Timeout(3.0, connect=1.5), transport=self.transport,
                          follow_redirects=False, trust_env=False) as client:
            for attempt in range(2):
                self.budget.consume(self.limit)
                temporary = None
                try:
                    response = client.post(url, json=payload, headers=headers)
                except httpx.TimeoutException:
                    temporary = "ROUTING_TIMEOUT"
                except httpx.RequestError:
                    temporary = "ROUTING_NETWORK"
                else:
                    status = response.status_code
                    if status == 200:
                        try:
                            body = response.json()
                            if not isinstance(body, dict):
                                raise ValueError
                            return body
                        except ValueError:
                            raise RoutingFailure("ROUTING_BAD_RESPONSE") from None
                    if status == 429:
                        raise RoutingFailure("GOOGLE_QUOTA", 429)
                    if status in (401, 403):
                        raise RoutingFailure("GOOGLE_ACCESS_DENIED")
                    if 500 <= status <= 599:
                        temporary = "ROUTING_UPSTREAM_UNAVAILABLE"
                    elif status == 404:
                        raise RoutingFailure("NO_ROUTE", 422)
                    else:
                        raise RoutingFailure("ROUTING_REQUEST_REJECTED", 422)
                if attempt == 1:
                    raise RoutingFailure(temporary)
                sleep(0.15)

    def autocomplete(self, query):
        # Per-request billing. Place IDs suffice for Compute Routes, so there is no Places session.
        body = self.request(PLACES_URL, PLACE_FIELDS, {"input": query, "languageCode": "vi", "includedRegionCodes": ["vn"]})
        try:
            return [PlaceOption(place_id=prediction["placeId"], display_text=prediction["text"]["text"])
                    for item in body.get("suggestions", []) if (prediction := item.get("placePrediction"))][:5]
        except (KeyError, TypeError, AttributeError, ValidationError):
            raise RoutingFailure("ROUTING_BAD_RESPONSE") from None

    def route(self, pickup, delivery, charger: ChargePoint | None):
        payload = {
            "origin": {"placeId": pickup}, "destination": {"placeId": delivery},
            "travelMode": "DRIVE", "routingPreference": "TRAFFIC_UNAWARE",
            "languageCode": "vi", "units": "METRIC",
        }
        if charger:
            payload["intermediates"] = [{"location": {"latLng": {
                "latitude": charger.latitude, "longitude": charger.longitude,
            }}}]
        body = self.request(ROUTES_URL, ROUTE_FIELDS, payload)
        try:
            routes = body.get("routes", [])
            if not routes:
                raise RoutingFailure("NO_ROUTE", 422)
            selected = routes[0]
            legs = [Leg(distance_m=leg["distanceMeters"], duration_s=duration_seconds(leg["duration"]))
                    for leg in selected["legs"]]
            # Compute Routes orders the legs by the input waypoints when optimization is omitted.
            if len(legs) != (2 if charger else 1):
                raise ValueError
            return Route(provider="google", calculated_at=utcnow(), legs=legs,
                         distance_m=selected["distanceMeters"], duration_s=duration_seconds(selected["duration"]))
        except (KeyError, IndexError, TypeError, ValueError, ValidationError):
            raise RoutingFailure("ROUTING_BAD_RESPONSE") from None


def provider_name():
    mode = os.environ.get("FLEET_ROUTING_PROVIDER", "")
    if mode not in ("mock", "google") or (mode == "mock" and not cfg.is_demo):
        raise RoutingFailure("ROUTING_PROVIDER_DISABLED")
    return mode


def selected_provider():
    if provider_name() == "mock":
        return MockRoutingProvider()
    try:
        limit = int(os.environ.get("FLEET_GOOGLE_REQUESTS_PER_MINUTE", "30"))
        if not 1 <= limit <= 600:
            raise ValueError
    except ValueError:
        raise RoutingFailure("ROUTING_LIMIT_INVALID") from None
    return GoogleRoutingProvider(os.environ.get("GOOGLE_MAPS_SERVER_API_KEY", "").strip(), limit)
