from datetime import timedelta
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator

ProviderName = Literal["mock", "google"]
Identifier = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
PlaceId = Annotated[str, StringConstraints(min_length=1, max_length=256, pattern=r"^[A-Za-z0-9_-]+$")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Search(Strict):
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]


class PlaceOption(BaseModel):
    place_id: PlaceId
    display_text: str = Field(min_length=1, max_length=400)


class Suggestions(BaseModel):
    provider: ProviderName
    items: list[PlaceOption]


class Window(Strict):
    starts_at: AwareDatetime
    ends_at: AwareDatetime

    @model_validator(mode="after")
    def ordered(self):
        if not timedelta(0) < self.ends_at - self.starts_at <= timedelta(days=7):
            raise ValueError("Use a positive time window of at most seven days")
        return self


class TaskInput(Window):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    pickup_place_id: PlaceId
    delivery_place_id: PlaceId
    pickup_service_min: int = Field(default=5, ge=0, le=240)
    delivery_service_min: int = Field(default=5, ge=0, le=240)

    @model_validator(mode="after")
    def distinct_stops(self):
        if self.pickup_place_id == self.delivery_place_id:
            raise ValueError("Pickup and delivery must be distinct")
        return self


class PlanInput(Strict):
    task: TaskInput
    provider: ProviderName
    charging_point_id: Identifier | None = None


class Candidate(Strict):
    vehicle_id: Identifier
    driver_id: UUID
    include_replay: bool = False


class PreviewInput(PlanInput):
    candidate: Candidate | None = None


class ConfirmInput(Candidate):
    plan_id: UUID


class ShiftInput(Window):
    vehicle_id: Identifier
    driver_id: UUID


class InstallationInput(Strict):
    battery_id: Identifier | None
    reference: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class InstallationView(BaseModel):
    installation_id: UUID | None
    vehicle_id: Identifier
    battery_id: Identifier | None
    valid_from: AwareDatetime | None


class ShiftView(ShiftInput):
    shift_id: UUID


class ChargePoint(BaseModel):
    charging_point_id: Identifier
    display_name: str
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    effective_power_kw: float = Field(gt=0, le=1000, allow_inf_nan=False)


class CatalogVehicle(BaseModel):
    vehicle_id: Identifier
    display_name: str
    battery_id: Identifier | None
    operating_state: str | None


class Driver(BaseModel):
    user_id: UUID
    display_name: str


class Catalog(BaseModel):
    provider: ProviderName
    replay_available: bool
    vehicles: list[CatalogVehicle]
    drivers: list[Driver]
    charging_points: list[ChargePoint]


class Leg(BaseModel):
    distance_m: int = Field(ge=0)
    duration_s: int = Field(ge=0)


class Route(BaseModel):
    provider: ProviderName
    calculated_at: AwareDatetime
    distance_m: int = Field(ge=0)
    duration_s: int = Field(ge=0)
    legs: list[Leg]


class BatteryReading(BaseModel):
    vehicle_id: Identifier
    battery_id: Identifier | None = None
    data_status: Literal["FRESH", "STALE", "MISSING", "INVALID", "UNAVAILABLE"]
    predicted_label: Literal["NORMAL", "ANOMALOUS"] | None = None
    prediction_id: UUID | None = None
    event_time: AwareDatetime | None = None
    as_of: AwareDatetime | None = None
    is_replay: bool | None = None
    inference_status: Literal["SUCCESS", "FAILED", "SKIPPED"] | None = None
    source_type: str | None = None
    reason: str | None = None


class ScheduledLeg(Leg):
    arrives_at: AwareDatetime
    departs_at: AwareDatetime
    consumed_kwh: float
    arrival_kwh: float
    departure_kwh: float
    charged_kwh: float
    charge_seconds: int
    stop_kind: Literal["CHARGE", "DELIVERY"]


class Feasibility(BaseModel):
    status: Literal["FEASIBLE", "BLOCKED"]
    reasons: list[str]
    starts_at: AwareDatetime | None = None
    finishes_at: AwareDatetime | None = None
    start_kwh: float | None = None
    reserve_kwh: float | None = None
    energy_source: str | None = None
    legs: list[ScheduledLeg] = Field(default_factory=list)


class Preview(BaseModel):
    route: Route | None
    routing_error: str | None = None
    feasibility: Feasibility
    battery: BatteryReading | None = None


class PlanView(BaseModel):
    plan_id: UUID
    version: int
    provider: ProviderName
    pickup_place_id: PlaceId
    delivery_place_id: PlaceId
    charging_point_id: Identifier | None


class AssignmentView(BaseModel):
    assignment_id: UUID
    plan_id: UUID
    vehicle_id: Identifier
    battery_id: Identifier
    driver_id: UUID
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    schedule: Feasibility
    assessment_prediction_id: UUID
    assessment_event_time: AwareDatetime
    assessment_is_replay: bool
    confirmed_at: AwareDatetime
    confirmed_by: UUID


class TaskView(BaseModel):
    task_id: UUID
    title: str
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    pickup_service_min: int
    delivery_service_min: int
    status: Literal["DRAFT", "ASSIGNED"]
    created_at: AwareDatetime
    plan: PlanView
    assignment: AssignmentView | None = None
