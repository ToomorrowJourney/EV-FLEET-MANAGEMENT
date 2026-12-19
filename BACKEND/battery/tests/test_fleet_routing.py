"""Offline verification for provider contracts, scoped battery reads and dispatch arithmetic."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import os
import unittest
from unittest.mock import patch

import httpx

from ev_battery.fleet.battery_reader import read_assessment
from ev_battery.fleet.energy import plan_energy
from ev_battery.fleet.routing import (
    PLACE_FIELDS, PLACES_URL, ROUTE_FIELDS, ROUTES_URL, GoogleRoutingProvider, MockRoutingProvider,
    RequestBudget, RoutingFailure,
)
from ev_battery.fleet.schemas import ChargePoint, TaskInput

NOW = datetime(2026, 12, 20, tzinfo=timezone.utc)


def charger(key="demo-charge-near"):
    return ChargePoint(charging_point_id=key, display_name="Điểm sạc mô phỏng",
                       latitude=10.8, longitude=106.68, effective_power_kw=30)


class RoutingTests(unittest.TestCase):
    def test_mock_exact_legs_and_no_route(self):
        mock = MockRoutingProvider()
        self.assertEqual([x.place_id for x in mock.autocomplete("kho")], ["demo-pickup"])
        start, end = "demo-pickup", "demo-delivery"
        direct = mock.route(start, end, None)
        self.assertEqual((direct.distance_m, direct.duration_s), (45000, 3600))
        stop = mock.route(start, end, charger())
        self.assertEqual([(x.distance_m, x.duration_s) for x in stop.legs], [(20000, 1800), (90000, 4200)])
        with self.assertRaisesRegex(RoutingFailure, "NO_ROUTE"):
            mock.route(end, start, None)

    def test_google_contract_uses_ids_minimal_fields_and_real_intermediate_stop(self):
        bodies = []

        def handle(request):
            payload = json.loads(request.content)
            bodies.append(payload)
            self.assertEqual(request.headers["X-Goog-Api-Key"], "fixture-only")
            if str(request.url) == PLACES_URL:
                self.assertEqual(request.headers["X-Goog-FieldMask"], PLACE_FIELDS)
                self.assertEqual(payload, {"input": "Bưu điện", "languageCode": "vi", "includedRegionCodes": ["vn"]})
                return httpx.Response(200, json={"suggestions": [
                    {"placePrediction": {"placeId": "place-alpha", "text": {"text": "Bưu điện"}}},
                ]})
            self.assertEqual(str(request.url), ROUTES_URL)
            self.assertEqual(request.headers["X-Goog-FieldMask"], ROUTE_FIELDS)
            self.assertEqual(payload["origin"], {"placeId": "place-alpha"})
            self.assertEqual(payload["destination"], {"placeId": "place-beta"})
            self.assertEqual(payload["travelMode"], "DRIVE")
            legs = [{"distanceMeters": 2000, "duration": "41.15s"}]
            if "intermediates" in payload:
                self.assertEqual(payload["intermediates"], [
                    {"location": {"latLng": {"latitude": 10.8, "longitude": 106.68}}},
                ])
                legs.append({"distanceMeters": 3500, "duration": "98s"})
            return httpx.Response(200, json={
                "routes": [{"distanceMeters": sum(x["distanceMeters"] for x in legs),
                            "duration": "139.15s" if len(legs) == 2 else "41.15s", "legs": legs}],
            })

        provider = GoogleRoutingProvider("fixture-only", transport=httpx.MockTransport(handle), budget=RequestBudget())
        self.assertEqual(provider.autocomplete("Bưu điện")[0].place_id, "place-alpha")
        self.assertEqual(provider.route("place-alpha", "place-beta", None).duration_s, 42)
        via = provider.route("place-alpha", "place-beta", charger())
        self.assertEqual(via.provider, "google")
        self.assertEqual((via.distance_m, via.duration_s), (5500, 140))
        self.assertEqual([x.duration_s for x in via.legs], [42, 98])
        self.assertEqual(len(bodies), 3)

    def test_no_route_quota_access_and_bounded_retries(self):
        cases = [
            (200, "NO_ROUTE", 1), (403, "GOOGLE_ACCESS_DENIED", 1), (429, "GOOGLE_QUOTA", 1),
            (503, "ROUTING_UPSTREAM_UNAVAILABLE", 2), (None, "ROUTING_TIMEOUT", 2),
        ]
        for status, reason, expected in cases:
            with self.subTest(status=status):
                seen = []

                def handle(request):
                    seen.append(request)
                    if status is None:
                        raise httpx.ReadTimeout("provider text", request=request)
                    return httpx.Response(status, json={"routes": [], "error": "upstream body"})

                provider = GoogleRoutingProvider("fixture-only", transport=httpx.MockTransport(handle), budget=RequestBudget())
                with patch("ev_battery.fleet.routing.sleep"), self.assertRaisesRegex(RoutingFailure, f"^{reason}$"):
                    provider.route("place-alpha", "place-beta", None)
                self.assertEqual(len(seen), expected)

    def test_no_call_with_empty_key_and_local_rate_limit(self):
        called = []

        def handle(request):
            called.append(request)
            return httpx.Response(200, json={"suggestions": []})

        transport = httpx.MockTransport(handle)
        with self.assertRaisesRegex(RoutingFailure, "GOOGLE_KEY_REQUIRED"):
            GoogleRoutingProvider("", transport=transport).autocomplete("abc")
        provider = GoogleRoutingProvider("fixture-only", limit=1, transport=transport, budget=RequestBudget())
        self.assertEqual(provider.autocomplete("abc"), [])
        with self.assertRaisesRegex(RoutingFailure, "ROUTING_RATE_LIMIT"):
            provider.autocomplete("abcd")
        self.assertEqual(len(called), 1)


class EnergyTests(unittest.TestCase):
    def setUp(self):
        self.task = TaskInput(
            title="Nhiệm vụ", starts_at=NOW, ends_at=NOW + timedelta(hours=3),
            pickup_place_id="demo-pickup", delivery_place_id="demo-delivery",
        )
        self.pack = {"full_kwh": Decimal("34"), "soc_fraction": Decimal("0.6"), "reserve_fraction": Decimal("0.2"),
                     "charge_ceiling_fraction": Decimal("0.8"), "nominal_kwh": Decimal("40"),
                     "soh_fraction": Decimal("0.85"), "source": "DEMO_PACK"}

    def compute(self, point):
        route = MockRoutingProvider().route("demo-pickup", "demo-delivery", point)
        return plan_energy(self.task, route, self.pack, Decimal("0.2"), point)

    def test_direct_and_energy_from_nominal_times_soh_once(self):
        self.assertEqual(self.compute(None).legs[0].arrival_kwh, 11.4)
        self.pack["full_kwh"] = None
        plan = self.compute(None)
        self.assertEqual((plan.start_kwh, plan.reserve_kwh), (20.4, 6.8))
        self.assertEqual(plan.finishes_at, NOW + timedelta(minutes=70))

    def test_charging_reserve_checked_before_power_and_duration(self):
        far = self.compute(charger("demo-charge-far"))
        self.assertEqual(far.reasons, ["RESERVE_AT_CHARGER"])
        self.assertEqual((far.legs[0].arrival_kwh, far.legs[0].charged_kwh), (6.4, 0.0))
        near = self.compute(charger())
        self.assertEqual(near.status, "FEASIBLE")
        self.assertEqual(near.legs[0].arrives_at, NOW + timedelta(minutes=35))
        self.assertEqual((near.legs[0].charged_kwh, near.legs[0].charge_seconds), (8.4, 1008))
        self.assertEqual(near.legs[1].arrival_kwh, near.reserve_kwh)
        self.assertEqual(near.finishes_at, NOW + timedelta(minutes=126, seconds=48))
        self.pack["charge_ceiling_fraction"] = Decimal("0.5")
        self.assertEqual(self.compute(charger()).reasons, ["RESERVE_AT_DELIVERY"])


class BatteryReadTests(unittest.TestCase):
    def test_cutoff_installation_and_explicit_replay(self):
        start = NOW - timedelta(minutes=10)
        item = {"vehicle_id": "EV", "battery_id": "PIN", "source_type": "SIMULATED", "is_replay": True,
                "event_time": (NOW - timedelta(minutes=2)).isoformat(), "inference_status": "SUCCESS",
                "predicted_label": "ANOMALOUS", "prediction_id": "0ba5aaf1-e1ef-4ede-bab4-afe0b2ca11ec"}
        responses = []

        def handle(request):
            self.assertEqual(request.url.path, "/api/v1/internal/battery-assessments")
            self.assertEqual(request.headers["Authorization"], "Bearer only-fixture")
            self.assertEqual(request.url.params["vehicle_id"], "EV")
            self.assertEqual(request.url.params["battery_id"], "PIN")
            self.assertEqual(request.url.params["from"], start.isoformat())
            self.assertEqual(request.url.params["to"], (NOW + timedelta(microseconds=1)).isoformat())
            responses.append(request.url.params.get("include_replay"))
            return httpx.Response(200, json={"data_status": "STALE", "as_of": NOW.isoformat(), "items": [item]})

        env = {"EV_FLEET_BATTERY_READ_TOKEN": "only-fixture", "EV_FLEET_BATTERY_BASE_URL": "https://example.invalid"}
        installation = {"battery_id": "PIN", "valid_from": start}
        with patch.dict(os.environ, env):
            route = httpx.MockTransport(handle)
            default = read_assessment("EV", installation, NOW, False, route)
            replay = read_assessment("EV", installation, NOW, True, route)
            self.assertEqual(default.data_status, "UNAVAILABLE")
            self.assertEqual((replay.data_status, replay.predicted_label), ("STALE", "ANOMALOUS"))
            item["event_time"] = (start - timedelta(seconds=1)).isoformat()
            self.assertEqual(read_assessment("EV", installation, NOW, True, route).data_status, "UNAVAILABLE")
        self.assertEqual(responses, [None, "true", "true"])
