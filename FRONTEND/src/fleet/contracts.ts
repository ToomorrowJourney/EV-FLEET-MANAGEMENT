import type { Provider } from './PlacePicker';

type Distance = { distance_m: number; duration_s: number };
export type Candidate = { vehicle_id: string; driver_id: string; include_replay: boolean };
export type TripWindow = { starts_at: string; ends_at: string };
export type Task = TripWindow & {
    title: string; pickup_place_id: string; delivery_place_id: string;
    pickup_service_min: number; delivery_service_min: number;
};
export type PlanInput = { task: Task; provider: Provider; charging_point_id: string | null };
export type Catalog = {
    provider: Provider;
    replay_available: boolean;
    vehicles: { vehicle_id: string; display_name: string; operating_state: string | null; battery_id: string | null }[];
    drivers: { user_id: string; display_name: string }[];
    charging_points: { charging_point_id: string; display_name: string; effective_power_kw: number }[];
};
export type Schedule = {
    status: 'BLOCKED' | 'FEASIBLE'; reasons: string[];
    starts_at: string | null; finishes_at: string | null; start_kwh: number | null; reserve_kwh: number | null;
    energy_source: string | null;
    legs: (Distance & {
        stop_kind: 'CHARGE' | 'DELIVERY'; arrives_at: string; departs_at: string;
        arrival_kwh: number; departure_kwh: number; consumed_kwh: number;
        charged_kwh: number; charge_seconds: number;
    })[];
};
export type Preview = {
    route: (Distance & { provider: Provider; calculated_at: string; legs: Distance[] }) | null;
    routing_error: string | null; feasibility: Schedule;
    battery: {
        vehicle_id: string; battery_id: string | null; data_status: string; predicted_label: string | null;
        prediction_id: string | null; is_replay: boolean | null; event_time: string | null;
    } | null;
};
export type TaskView = TripWindow & {
    task_id: string; title: string; status: 'DRAFT' | 'ASSIGNED';
    pickup_service_min: number; delivery_service_min: number;
    plan: Omit<PlanInput, 'task'> & Pick<Task, 'pickup_place_id' | 'delivery_place_id'> & { plan_id: string; version: number };
    assignment: (TripWindow & {
        assignment_id: string; vehicle_id: string; battery_id: string; driver_id: string;
        schedule: Schedule; assessment_prediction_id: string; assessment_is_replay: boolean;
    }) | null;
};
