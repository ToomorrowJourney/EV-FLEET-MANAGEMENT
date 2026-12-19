import { useEffect, useState } from 'react';

export type Identity = {
    user_id: string;
    display_name: string;
    username: string;
    role_code: string;
    csrf_token: string;
};
export type Job = { job_id: string; status: string; progress_percent: number; error_code: string | null };
export type ImportReceipt = { job_id: string; dataset_version_id: string };
export type ReplayReceipt = { job_id: string; run_id: string };
export type Source = { source_id: string; source_name: string; source_type: string; status: string; mapping_config: {
    reader: { format: string }; measurement_level: string; mapping_version: string;
} };
export type Dataset = { dataset_version_id: string; profile_id: string; dataset_name: string; version_tag: string;
    status: string; created_at: string; source_id: string };
export type Quality = { total_rows: number; valid_rows: number; invalid_rows: number; warning_rows: number; passed: boolean;
    details: { duplicate_rows?: number; series?: Record<string, { count: number; vehicle?: string }> };
    issues: { raw_locator: string; related_locator: string | null; code: string; field: string }[] };
export type Versions = {
    model_version_id?: string; policy_version_id?: string; model_name?: string; policy_name?: string;
    status: string; version_tag: string; profile_id: string;
};
export type Catalog = {
    vehicles: { vehicle_id: string; display_name: string }[];
    batteries: { battery_id: string; profile_id: string; display_name: string }[];
};
export type Run = { run_id: string; status: string; created_at: string; ended_at: string | null;
    model_version_id: string; policy_version_id: string; dataset_version_id: string;
    config_snapshot: { expected: number; source_type: string; measurement_level: string; speed: number };
    counters?: Counters };
export type Counters = { broker_ack?: number; processed?: number; reconciled?: number; quarantined?: number; failed?: number;
    backlog?: number; duplicates?: number; conflicts?: number; registered?: number };
export type Pipeline = { database: string; kafka: string; workers: { worker: string; active: boolean; updated_at: string }[] };
export type Metrics = { run: Counters; outbox: { status: string; total: number }[] };
export type Observation = { run_id: string; event_id: string; event_time: string; vehicle_id: string; battery_id: string;
    source_type: string | null; is_replay: boolean | null; policy_version_id: string };
export type Prediction = Observation & { prediction_id: string; processing_status: string; predicted_label: string | null;
    model_version_id: string; inference_ms: number | null; evaluated_at: string; model_votes: Record<string, string>;
    reason_code: string | null; input_snapshot: { voltage_v?: number; temperature_c?: number } };
export type Telemetry = Observation & { voltage_v: number; temperature_c: number; current_a: number | null; soc_fraction: number | null };
export type Evidence = { prediction: Prediction; telemetry: Telemetry | null; dataset_version_id: string;
    source_sample_id: string | null; raw_locator: string | null; model_version_id: string; policy_version_id: string;
    event: { event_time: string; raw_payload: { source_type?: string; is_replay?: boolean } } };
export type Page<T> = { items: T[]; next_cursor: string | null };
export type Alert = { alert_id: string; run_id: string; vehicle_id: string; battery_id: string; technical_status: string;
    policy_version_id: string; severity: string; opened_at: string; source_type?: string; delivery_status?: string; receipt_reference?: string;
    evidence?: { prediction_id: string; linked_at: string }[] };
export type Delivery = { delivery_id: string; destination: string; status: string; receipt_reference: string | null; acknowledged_at: string | null;
    attempt_count: number; last_error: string | null; attempts: { attempt_no: number; http_status: number | null; outcome: string }[] };
export type Quarantine = { quarantine_id: string; event_id: string | null; run_id: string | null; error_code: string;
    stage: string; kafka_topic: string | null; kafka_partition: number | null; kafka_offset: number | null; created_at: string };

export class BatteryApiError extends Error {
    constructor(message: string, public status = 0, public requestId?: string) {
        super(message);
    }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
    let response: Response;
    try {
        response = await fetch('/api/v1' + path, { credentials: 'same-origin', ...init });
    } catch (error) {
        if (error instanceof DOMException && error.name === 'AbortError') throw error;
        throw new BatteryApiError('Chưa kết nối được dịch vụ pin.');
    }
    if (response.status === 204) return undefined as T;
    const body = await response.json().catch(() => null);
    if (!response.ok || body === null) {
        const hint = response.status === 401 ? 'Phiên dịch vụ pin cần đăng nhập.'
            : response.status === 403 ? 'Kiểm tra quyền tài khoản pin và địa chỉ truy cập đã cấu hình.'
            : 'Dịch vụ pin chưa trả kết quả.';
        throw new BatteryApiError(typeof body?.message === 'string' ? body.message : hint, response.status, body?.request_id);
    }
    return body as T;
}

export function batteryGet<T>(path: string, signal?: AbortSignal) {
    return call<T>(path, { signal });
}

export function batteryPost<T>(path: string, body?: object | FormData, csrf?: string, requestKey?: string, signal?: AbortSignal) {
    const headers = new Headers();
    if (body && !(body instanceof FormData)) headers.set('Content-Type', 'application/json');
    if (csrf) headers.set('X-CSRF-Token', csrf);
    if (requestKey) headers.set('Idempotency-Key', requestKey);
    return call<T>(path, {
        method: 'POST',
        body: body instanceof FormData ? body : body ? JSON.stringify(body) : undefined,
        headers,
        signal,
    });
}

export function useBatteryQuery<T>(path: string | null, revision = 0) {
    const [result, setResult] = useState<{ path: string; revision: number; data?: T; error?: string }>();
    useEffect(() => {
        if (!path) return;
        const controller = new AbortController();
        batteryGet<T>(path, controller.signal)
            .then((data) => setResult({ path, revision, data }))
            .catch((error: unknown) => {
                if (!controller.signal.aborted) setResult({
                    path, revision, error: error instanceof Error ? error.message : 'Yêu cầu chưa hoàn tất.',
                });
            });
        return () => controller.abort();
    }, [path, revision]);
    const current = result?.path === path ? result : undefined;
    return { data: current?.data, error: current?.error, loading: Boolean(path && current?.revision !== revision) };
}

