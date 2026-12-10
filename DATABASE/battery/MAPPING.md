# Mapping ERD sang lược đồ quan hệ - EV Battery v1.0

Nguồn chuẩn: sql/00_shared_demo.sql + sql/01_create_schema.sql, đối chiếu bằng PostgreSQL catalogue.
Có **18 bảng phân hệ pin** và **3 bảng tham chiếu/demo dùng chung**. Không phải 21 chức năng.
PK gạch dưới; FK ghi riêng theo tổ hợp. ERD chi tiết lược bớt thuộc tính kỹ thuật; danh sách dưới đây đủ mọi cột.
Các bảng màu xám trên hình là tham chiếu lặp; không tạo thêm bảng. Tên tiếng Anh trong hình trùng tên SQL.

## 01. HỒ SƠ PIN - `ev_battery.battery_profile`

**BATTERY_PROFILE** (<u>profile_id</u>, profile_code, description, measurement_level, chemistry, voltage_unit, temperature_unit, schema_version, validation_rules, is_active, created_at).

- **PK:** (profile_id).
- **UQ:** (profile_code).
- **NOT NULL:** profile_id, profile_code, measurement_level, chemistry, voltage_unit, temperature_unit, schema_version, validation_rules, is_active, created_at.
- CHECK (((measurement_level)::text = ANY ((ARRAY['CELL'::character varying, 'PACK'::character varying])::text[]))).
- CHECK (((temperature_unit)::text = 'C'::text)).
- CHECK ((jsonb_typeof(validation_rules) = 'object'::text)).
- CHECK (((voltage_unit)::text = 'V'::text)).

## 02. NGUỒN DỮ LIỆU - `ev_battery.data_source`

**DATA_SOURCE** (<u>source_id</u>, source_code, source_name, source_type, profile_id, mapping_config, config_revision, status, created_by, created_at, updated_at).

- **PK:** (source_id).
- **FK:** (created_by) → `ev_shared.app_user` (user_id).
- **FK:** (profile_id) → `ev_battery.battery_profile` (profile_id).
- **UQ:** (source_code).
- **UQ:** (source_id, profile_id).
- **NOT NULL:** source_id, source_code, source_name, source_type, profile_id, mapping_config, config_revision, status, created_by, created_at, updated_at.
- CHECK ((config_revision > 0)).
- CHECK ((jsonb_typeof(mapping_config) = 'object'::text)).
- CHECK (((source_type)::text = ANY ((ARRAY['SIMULATED'::character varying, 'PUBLIC_DATASET'::character varying, 'REAL_DEVICE'::character varying])::text[]))).
- CHECK (((status)::text = ANY ((ARRAY['ACTIVE'::character varying, 'INACTIVE'::character varying])::text[]))).

## 03. PHIÊN BẢN DỮ LIỆU - `ev_battery.dataset_version`

**DATASET_VERSION** (<u>dataset_version_id</u>, source_id, profile_id, dataset_name, version_tag, storage_uri, checksum_sha256, schema_version, source_config_snapshot, manifest, status, created_by, created_at, published_at).

- **PK:** (dataset_version_id).
- **FK:** (created_by) → `ev_shared.app_user` (user_id).
- **FK:** (source_id, profile_id) → `ev_battery.data_source` (source_id, profile_id).
- **UQ:** (dataset_version_id, source_id, profile_id).
- **UQ:** (source_id, dataset_name, version_tag).
- **NOT NULL:** dataset_version_id, source_id, profile_id, dataset_name, version_tag, storage_uri, checksum_sha256, schema_version, source_config_snapshot, manifest, status, created_by, created_at.
- CHECK ((((status)::text <> ALL ((ARRAY['PUBLISHED'::character varying, 'RETIRED'::character varying])::text[])) OR (published_at IS NOT NULL))).
- CHECK (((checksum_sha256)::text ~ '^[0-9a-f]{64}$'::text)).
- CHECK ((jsonb_typeof(manifest) = 'object'::text)).
- CHECK ((jsonb_typeof(source_config_snapshot) = 'object'::text)).
- CHECK (((status)::text = ANY ((ARRAY['DRAFT'::character varying, 'VALIDATING'::character varying, 'READY'::character varying, 'PUBLISHED'::character varying, 'RETIRED'::character varying, 'REJECTED'::character varying])::text[]))).
- CHECK ((btrim(storage_uri) <> ''::text)).

## 04. BÁO CÁO CHẤT LƯỢNG - `ev_battery.quality_report`

**QUALITY_REPORT** (<u>report_id</u>, dataset_version_id, validator_version, rules_snapshot, total_rows, valid_rows, invalid_rows, warning_rows, passed, details, checked_at).

- **PK:** (report_id).
- **FK:** (dataset_version_id) → `ev_battery.dataset_version` (dataset_version_id).
- **NOT NULL:** report_id, dataset_version_id, validator_version, rules_snapshot, total_rows, valid_rows, invalid_rows, warning_rows, passed, details, checked_at.
- CHECK ((total_rows = (valid_rows + invalid_rows))).
- CHECK ((warning_rows <= total_rows)).
- CHECK (((NOT passed) OR ((invalid_rows = 0) AND (total_rows > 0)))).
- CHECK ((jsonb_typeof(details) = 'object'::text)).
- CHECK ((invalid_rows >= 0)).
- CHECK ((jsonb_typeof(rules_snapshot) = 'object'::text)).
- CHECK ((total_rows >= 0)).
- CHECK ((valid_rows >= 0)).
- CHECK ((warning_rows >= 0)).

## 05. PHIÊN BẢN MÔ HÌNH - `ev_battery.model_version`

**MODEL_VERSION** (<u>model_version_id</u>, profile_id, model_name, version_tag, model_kind, artifact_uri, artifact_sha256, feature_schema, label_mapping, training_manifest, library_versions, status, created_by, created_at).

- **PK:** (model_version_id).
- **FK:** (created_by) → `ev_shared.app_user` (user_id).
- **FK:** (profile_id) → `ev_battery.battery_profile` (profile_id).
- **UQ:** (model_name, version_tag).
- **UQ:** (model_version_id, profile_id).
- **NOT NULL:** model_version_id, profile_id, model_name, version_tag, model_kind, artifact_uri, artifact_sha256, feature_schema, label_mapping, training_manifest, library_versions, status, created_by, created_at.
- CHECK (((artifact_sha256)::text ~ '^[0-9a-f]{64}$'::text)).
- CHECK ((btrim(artifact_uri) <> ''::text)).
- CHECK (((jsonb_typeof(feature_schema) = 'array'::text) AND (jsonb_array_length(feature_schema) > 0))).
- CHECK ((jsonb_typeof(label_mapping) = 'object'::text)).
- CHECK ((jsonb_typeof(library_versions) = 'object'::text)).
- CHECK (((model_kind)::text = 'IFD_PROTOTYPE'::text)).
- CHECK (((status)::text = ANY ((ARRAY['REGISTERED'::character varying, 'VALIDATED'::character varying, 'RETIRED'::character varying])::text[]))).
- CHECK ((jsonb_typeof(training_manifest) = 'object'::text)).

## 06. PHIÊN BẢN CHÍNH SÁCH - `ev_battery.policy_version`

**POLICY_VERSION** (<u>policy_version_id</u>, profile_id, policy_name, version_tag, config, status, created_by, created_at).

- **PK:** (policy_version_id).
- **FK:** (created_by) → `ev_shared.app_user` (user_id).
- **FK:** (profile_id) → `ev_battery.battery_profile` (profile_id).
- **UQ:** (policy_name, version_tag).
- **UQ:** (policy_version_id, profile_id).
- **NOT NULL:** policy_version_id, profile_id, policy_name, version_tag, config, status, created_by, created_at.
- CHECK ((jsonb_typeof(config) = 'object'::text)).
- CHECK (((status)::text = ANY ((ARRAY['DRAFT'::character varying, 'PUBLISHED'::character varying, 'RETIRED'::character varying])::text[]))).

## 07. CẤU HÌNH ĐANG CHỌN - `ev_battery.runtime_binding`

**RUNTIME_BINDING** (<u>profile_id</u>, model_version_id, policy_version_id, revision, changed_by, changed_at).

- **PK:** (profile_id).
- **FK:** (changed_by) → `ev_shared.app_user` (user_id).
- **FK:** (model_version_id, profile_id) → `ev_battery.model_version` (model_version_id, profile_id).
- **FK:** (policy_version_id, profile_id) → `ev_battery.policy_version` (policy_version_id, profile_id).
- **FK:** (profile_id) → `ev_battery.battery_profile` (profile_id).
- **NOT NULL:** profile_id, model_version_id, policy_version_id, revision, changed_by, changed_at.
- CHECK ((revision > 0)).

## 08. TÁC VỤ NỀN - `ev_battery.background_job`

**BACKGROUND_JOB** (<u>job_id</u>, job_type, status, requested_by, dataset_version_id, quarantine_id, parameters, progress_percent, attempt_count, result_uri, error_code, error_message, created_at, started_at, finished_at).

- **PK:** (job_id).
- **FK:** (dataset_version_id) → `ev_battery.dataset_version` (dataset_version_id).
- **FK:** (requested_by) → `ev_shared.app_user` (user_id).
- **FK:** (quarantine_id) → `ev_battery.quarantine_record` (quarantine_id).
- **NOT NULL:** job_id, job_type, status, requested_by, parameters, progress_percent, attempt_count, created_at.
- CHECK ((attempt_count >= 0)).
- CHECK (((started_at IS NULL) OR (started_at >= created_at))).
- CHECK (((finished_at IS NULL) OR ((started_at IS NOT NULL) AND (finished_at >= started_at)))).
- CHECK ((((job_type)::text = 'RECHECK'::text) = (quarantine_id IS NOT NULL))).
- CHECK (((job_type)::text = ANY ((ARRAY['IMPORT'::character varying, 'REPLAY'::character varying, 'RECHECK'::character varying, 'EXPORT'::character varying])::text[]))).
- CHECK ((jsonb_typeof(parameters) = 'object'::text)).
- CHECK (((progress_percent >= (0)::numeric) AND (progress_percent <= (100)::numeric))).
- CHECK (((status)::text = ANY ((ARRAY['PENDING'::character varying, 'RUNNING'::character varying, 'SUCCEEDED'::character varying, 'FAILED'::character varying, 'CANCELLED'::character varying])::text[]))).

## 09. PHIÊN PHÁT LẠI - `ev_battery.replay_run`

**REPLAY_RUN** (<u>run_id</u>, job_id, dataset_version_id, source_id, profile_id, model_version_id, policy_version_id, rerun_of, replay_speed, config_snapshot, status, requested_by, created_at, started_at, ended_at).

- **PK:** (run_id).
- **FK:** (dataset_version_id, source_id, profile_id) → `ev_battery.dataset_version` (dataset_version_id, source_id, profile_id).
- **FK:** (job_id) → `ev_battery.background_job` (job_id).
- **FK:** (model_version_id, profile_id) → `ev_battery.model_version` (model_version_id, profile_id).
- **FK:** (policy_version_id, profile_id) → `ev_battery.policy_version` (policy_version_id, profile_id).
- **FK:** (requested_by) → `ev_shared.app_user` (user_id).
- **FK:** (rerun_of) → `ev_battery.replay_run` (run_id).
- **UQ:** (job_id).
- **UQ:** (run_id, model_version_id, profile_id).
- **UQ:** (run_id, policy_version_id, profile_id).
- **UQ:** (run_id, source_id, profile_id).
- **NOT NULL:** run_id, job_id, dataset_version_id, source_id, profile_id, model_version_id, policy_version_id, replay_speed, config_snapshot, status, requested_by, created_at.
- CHECK (((started_at IS NULL) OR (started_at >= created_at))).
- CHECK (((ended_at IS NULL) OR ((started_at IS NOT NULL) AND (ended_at >= started_at)))).
- CHECK ((jsonb_typeof(config_snapshot) = 'object'::text)).
- CHECK (((replay_speed > (0)::numeric) AND (replay_speed <= (1000)::numeric))).
- CHECK (((status)::text = ANY ((ARRAY['CREATED'::character varying, 'RUNNING'::character varying, 'STOP_REQUESTED'::character varying, 'STOPPED'::character varying, 'COMPLETED'::character varying, 'FAILED'::character varying])::text[]))).

## 10. SỔ SỰ KIỆN - `ev_battery.event_registry`

**EVENT_REGISTRY** (<u>run_id</u>, <u>event_id</u>, source_id, profile_id, vehicle_id, battery_id, event_time, source_time_s, ingested_at, payload_sha256, raw_payload, processing_status, processed_at).

- **PK:** (run_id, event_id).
- **FK:** (battery_id, profile_id) → `ev_shared.battery` (battery_id, profile_id).
- **FK:** (run_id, source_id, profile_id) → `ev_battery.replay_run` (run_id, source_id, profile_id).
- **FK:** (vehicle_id) → `ev_shared.vehicle` (vehicle_id).
- **UQ:** (run_id, event_id, event_time, profile_id, vehicle_id, battery_id).
- **UQ:** (run_id, event_id, profile_id, vehicle_id, battery_id).
- **NOT NULL:** run_id, event_id, source_id, profile_id, vehicle_id, battery_id, event_time, ingested_at, payload_sha256, raw_payload, processing_status.
- CHECK (((processed_at IS NULL) OR (processed_at >= ingested_at))).
- CHECK ((btrim((event_id)::text) <> ''::text)).
- CHECK (((payload_sha256)::text ~ '^[0-9a-f]{64}$'::text)).
- CHECK (((processing_status)::text = ANY ((ARRAY['RECEIVED'::character varying, 'PROCESSED'::character varying, 'QUARANTINED'::character varying, 'FAILED'::character varying])::text[]))).
- CHECK ((jsonb_typeof(raw_payload) = 'object'::text)).
- CHECK (((source_time_s IS NULL) OR ((source_time_s >= (0)::double precision) AND (source_time_s < 'Infinity'::double precision)))).

## 11. SỐ ĐO TELEMETRY - `ev_battery.telemetry`

**TELEMETRY** (<u>event_time</u>, <u>run_id</u>, <u>event_id</u>, profile_id, vehicle_id, battery_id, voltage_v, temperature_c, current_a, soc_fraction, quality_flags, normalization_version, stored_at).

- **PK:** (event_time, run_id, event_id).
- **FK:** (run_id, event_id, event_time, profile_id, vehicle_id, battery_id) → `ev_battery.event_registry` (run_id, event_id, event_time, profile_id, vehicle_id, battery_id).
- **NOT NULL:** event_time, run_id, event_id, profile_id, vehicle_id, battery_id, voltage_v, temperature_c, quality_flags, normalization_version, stored_at.
- CHECK (((current_a IS NULL) OR ((current_a > '-Infinity'::double precision) AND (current_a < 'Infinity'::double precision)))).
- CHECK ((jsonb_typeof(quality_flags) = 'object'::text)).
- CHECK (((soc_fraction IS NULL) OR ((soc_fraction >= (0)::double precision) AND (soc_fraction <= (1)::double precision)))).
- CHECK (((temperature_c >= ('-273.15'::numeric)::double precision) AND (temperature_c < 'Infinity'::double precision))).
- CHECK (((voltage_v >= (0)::double precision) AND (voltage_v < 'Infinity'::double precision))).

## 12. DỮ LIỆU CÁCH LY - `ev_battery.quarantine_record`

**QUARANTINE_RECORD** (<u>quarantine_id</u>, run_id, event_id, raw_envelope, kafka_topic, kafka_partition, kafka_offset, error_code, reason, stage, status, details, created_at, resolved_at).

- **PK:** (quarantine_id).
- **FK:** (run_id, event_id) → `ev_battery.event_registry` (run_id, event_id).
- **UQ:** (kafka_topic, kafka_partition, kafka_offset).
- **NOT NULL:** quarantine_id, raw_envelope, error_code, reason, stage, status, details, created_at.
- CHECK ((((kafka_topic IS NULL) AND (kafka_partition IS NULL) AND (kafka_offset IS NULL)) OR ((kafka_topic IS NOT NULL) AND (kafka_partition IS NOT NULL) AND (kafka_offset IS NOT NULL)))).
- CHECK (((resolved_at IS NULL) OR (resolved_at >= created_at))).
- CHECK ((((status)::text = 'RESOLVED'::text) = (resolved_at IS NOT NULL))).
- CHECK ((jsonb_typeof(details) = 'object'::text)).
- CHECK ((kafka_offset >= 0)).
- CHECK ((kafka_partition >= 0)).
- CHECK (((stage)::text = ANY ((ARRAY['INGEST'::character varying, 'SCHEMA'::character varying, 'MAPPING'::character varying, 'VALIDATION'::character varying, 'INFERENCE'::character varying, 'PROCESSING'::character varying])::text[]))).
- CHECK (((status)::text = ANY ((ARRAY['OPEN'::character varying, 'RECHECKING'::character varying, 'RESOLVED'::character varying, 'IGNORED'::character varying])::text[]))).

## 13. KẾT QUẢ ĐÁNH GIÁ - `ev_battery.prediction`

**PREDICTION** (<u>prediction_id</u>, run_id, event_id, profile_id, vehicle_id, battery_id, model_version_id, attempt_no, input_snapshot, processing_status, predicted_label, model_votes, reason_code, inference_ms, evaluated_at).

- **PK:** (prediction_id).
- **FK:** (run_id, event_id, profile_id, vehicle_id, battery_id) → `ev_battery.event_registry` (run_id, event_id, profile_id, vehicle_id, battery_id).
- **FK:** (run_id, model_version_id, profile_id) → `ev_battery.replay_run` (run_id, model_version_id, profile_id).
- **UQ:** (prediction_id, run_id, profile_id, vehicle_id, battery_id).
- **UQ:** (run_id, event_id, model_version_id, attempt_no).
- **NOT NULL:** prediction_id, run_id, event_id, profile_id, vehicle_id, battery_id, model_version_id, attempt_no, input_snapshot, processing_status, model_votes, evaluated_at.
- CHECK ((attempt_no > 0)).
- CHECK (((((processing_status)::text = 'SUCCESS'::text) AND (predicted_label IS NOT NULL) AND (reason_code IS NULL)) OR (((processing_status)::text = ANY ((ARRAY['FAILED'::character varying, 'SKIPPED'::character varying])::text[])) AND (predicted_label IS NULL) AND (reason_code IS NOT NULL)))).
- CHECK ((((processing_status)::text <> 'SUCCESS'::text) OR COALESCE(((jsonb_typeof((input_snapshot -> 'voltage_v'::text)) = 'number'::text) AND (jsonb_typeof((input_snapshot -> 'temperature_c'::text)) = 'number'::text)), false))).
- CHECK (((inference_ms >= (0)::numeric) AND (inference_ms < 'Infinity'::numeric))).
- CHECK ((jsonb_typeof(input_snapshot) = 'object'::text)).
- CHECK ((jsonb_typeof(model_votes) = 'object'::text)).
- CHECK (((predicted_label)::text = ANY ((ARRAY['NORMAL'::character varying, 'ANOMALOUS'::character varying])::text[]))).
- CHECK (((processing_status)::text = ANY ((ARRAY['SUCCESS'::character varying, 'FAILED'::character varying, 'SKIPPED'::character varying])::text[]))).

## 14. CẢNH BÁO - `ev_battery.alert`

**ALERT** (<u>alert_id</u>, run_id, profile_id, vehicle_id, battery_id, policy_version_id, alert_code, severity, technical_status, opened_at, last_seen_at, resolved_at).

- **PK:** (alert_id).
- **FK:** (battery_id, profile_id) → `ev_shared.battery` (battery_id, profile_id).
- **FK:** (run_id, policy_version_id, profile_id) → `ev_battery.replay_run` (run_id, policy_version_id, profile_id).
- **FK:** (vehicle_id) → `ev_shared.vehicle` (vehicle_id).
- **UQ:** (alert_id, run_id, profile_id, vehicle_id, battery_id).
- **NOT NULL:** alert_id, run_id, profile_id, vehicle_id, battery_id, policy_version_id, alert_code, severity, technical_status, opened_at, last_seen_at.
- CHECK ((last_seen_at >= opened_at)).
- CHECK (((((technical_status)::text = 'OPEN'::text) AND (resolved_at IS NULL)) OR (((technical_status)::text = 'RESOLVED'::text) AND (resolved_at IS NOT NULL) AND (resolved_at >= last_seen_at)))).
- CHECK (((severity)::text = ANY ((ARRAY['INFO'::character varying, 'WARNING'::character varying, 'CRITICAL'::character varying])::text[]))).
- CHECK (((technical_status)::text = ANY ((ARRAY['OPEN'::character varying, 'RESOLVED'::character varying])::text[]))).

## 15. BẰNG CHỨNG CẢNH BÁO - `ev_battery.alert_evidence`

**ALERT_EVIDENCE** (<u>alert_id</u>, <u>prediction_id</u>, run_id, profile_id, vehicle_id, battery_id, linked_at).

- **PK:** (alert_id, prediction_id).
- **FK:** (alert_id, run_id, profile_id, vehicle_id, battery_id) → `ev_battery.alert` (alert_id, run_id, profile_id, vehicle_id, battery_id).
- **FK:** (prediction_id, run_id, profile_id, vehicle_id, battery_id) → `ev_battery.prediction` (prediction_id, run_id, profile_id, vehicle_id, battery_id).
- **NOT NULL:** alert_id, prediction_id, run_id, profile_id, vehicle_id, battery_id, linked_at.

## 16. THÔNG ĐIỆP CHUYỂN GIAO - `ev_battery.delivery_outbox`

**DELIVERY_OUTBOX** (<u>delivery_id</u>, alert_id, destination, payload, status, attempt_count, next_attempt_at, locked_until, last_error, receipt_reference, created_at, acknowledged_at).

- **PK:** (delivery_id).
- **FK:** (alert_id) → `ev_battery.alert` (alert_id).
- **UQ:** (alert_id, destination).
- **NOT NULL:** delivery_id, alert_id, destination, payload, status, attempt_count, next_attempt_at, created_at.
- CHECK ((attempt_count >= 0)).
- CHECK (COALESCE(((payload ->> 'delivery_id'::text) = (delivery_id)::text), false)).
- CHECK (COALESCE(((payload ->> 'alert_id'::text) = (alert_id)::text), false)).
- CHECK (((((status)::text = 'ACKNOWLEDGED'::text) AND (acknowledged_at IS NOT NULL) AND (receipt_reference IS NOT NULL)) OR (((status)::text <> 'ACKNOWLEDGED'::text) AND (acknowledged_at IS NULL)))).
- CHECK (((acknowledged_at IS NULL) OR (acknowledged_at >= created_at))).
- CHECK ((jsonb_typeof(payload) = 'object'::text)).
- CHECK (((status)::text = ANY ((ARRAY['PENDING'::character varying, 'SENDING'::character varying, 'RETRY'::character varying, 'ACKNOWLEDGED'::character varying, 'REJECTED'::character varying, 'DEAD_LETTER'::character varying])::text[]))).

## 17. LẦN THỬ GỬI - `ev_battery.delivery_attempt`

**DELIVERY_ATTEMPT** (<u>delivery_id</u>, <u>attempt_no</u>, started_at, finished_at, outcome, http_status, response_metadata, error_message).

- **PK:** (delivery_id, attempt_no).
- **FK:** (delivery_id) → `ev_battery.delivery_outbox` (delivery_id).
- **NOT NULL:** delivery_id, attempt_no, started_at, finished_at, outcome, response_metadata.
- CHECK ((attempt_no > 0)).
- CHECK ((finished_at >= started_at)).
- CHECK ((((outcome)::text <> 'ACKNOWLEDGED'::text) OR COALESCE(((http_status >= 200) AND (http_status <= 299)), false))).
- CHECK (((http_status >= 100) AND (http_status <= 599))).
- CHECK (((outcome)::text = ANY ((ARRAY['ACKNOWLEDGED'::character varying, 'RETRYABLE_ERROR'::character varying, 'REJECTED'::character varying])::text[]))).
- CHECK ((jsonb_typeof(response_metadata) = 'object'::text)).

## 18. NHẬT KÝ KIỂM TOÁN - `ev_battery.audit_log`

**AUDIT_LOG** (<u>audit_id</u>, actor_kind, actor_user_id, action, resource_type, resource_id, request_id, before_data, after_data, occurred_at).

- **PK:** (audit_id).
- **FK:** (actor_user_id) → `ev_shared.app_user` (user_id).
- **NOT NULL:** audit_id, actor_kind, action, resource_type, resource_id, occurred_at.
- CHECK (((actor_kind)::text = ANY ((ARRAY['USER'::character varying, 'SYSTEM'::character varying])::text[]))).
- CHECK ((((actor_kind)::text = 'USER'::text) = (actor_user_id IS NOT NULL))).

## 19. TÀI KHOẢN DÙNG CHUNG - `ev_shared.app_user`

**APP_USER** (<u>user_id</u>, username, display_name, role_code, is_active, created_at).

- **PK:** (user_id).
- **UQ:** (username).
- **NOT NULL:** user_id, username, display_name, role_code, is_active, created_at.
- CHECK (((role_code)::text = ANY ((ARRAY['ADMIN'::character varying, 'DRIVER'::character varying, 'MANAGER'::character varying, 'TECHNICIAN'::character varying])::text[]))).
- CHECK ((btrim((username)::text) <> ''::text)).

## 20. XE DÙNG CHUNG - `ev_shared.vehicle`

**VEHICLE** (<u>vehicle_id</u>, display_name, status, created_at).

- **PK:** (vehicle_id).
- **NOT NULL:** vehicle_id, display_name, status, created_at.
- CHECK (((status)::text = ANY ((ARRAY['ACTIVE'::character varying, 'INACTIVE'::character varying])::text[]))).
- CHECK ((btrim((vehicle_id)::text) <> ''::text)).

## 21. PIN DÙNG CHUNG - `ev_shared.battery`

**BATTERY** (<u>battery_id</u>, display_name, profile_id, status, created_at).

- **PK:** (battery_id).
- **FK:** (profile_id) → `ev_battery.battery_profile` (profile_id).
- **UQ:** (battery_id, profile_id).
- **NOT NULL:** battery_id, display_name, profile_id, status, created_at.
- CHECK ((btrim((battery_id)::text) <> ''::text)).
- CHECK (((status)::text = ANY ((ARRAY['ACTIVE'::character varying, 'INACTIVE'::character varying])::text[]))).

## Quy tắc ánh xạ và ràng buộc bổ sung

1. Quan hệ 1-N được ánh xạ bằng FK ở phía N; quan hệ 1-1 thêm PK/UQ ở phía phụ thuộc.
2. Quan hệ N-N giữa cảnh báo và kết quả được tách thành `alert_evidence` có PK ghép `(alert_id,prediction_id)`.
3. `delivery_attempt` có khóa ghép `(delivery_id,attempt_no)`; `attempt_no` chỉ duy nhất trong một thông điệp.
4. Sự kiện logic duy nhất theo `(run_id,event_id)`. `telemetry` có PK vật lý chứa `event_time` để tương thích hypertable.
5. FK ghép bảo đảm cùng profile, nguồn, phiên, xe và pin. Các cột ngữ cảnh lặp ở `alert_evidence` là có chủ đích để DB kiểm tra FK ghép.
6. Các số đếm biểu đồ và trạng thái tươi/cũ là dữ liệu dẫn xuất, không thêm bảng riêng chỉ để lưu số hiển thị.
7. `quarantine_record` được phép không có FK sự kiện nếu envelope hỏng. Hai cột run/event phải cùng NULL hoặc cùng có giá trị.
8. `background_job.parameters`, manifest, input snapshot, cấu hình và raw payload dùng JSONB cho nội dung biến đổi; khóa nghiệp vụ và quan hệ vẫn dùng cột/FK rõ ràng.
9. Phân quyền tài xế theo xe/ca/thời gian; lịch sử gán pin vào xe; kiểm tra file/model thật; và toàn bộ state machine không được tuyên bố đã bảo đảm chỉ bằng DDL này. Chúng cần module dùng chung và FastAPI.
10. Bảng `audit_log.resource_id` là tham chiếu đa hình có chủ đích, không giả là FK tới mọi bảng. JSONB không được xem là tự kiểm tra được toàn bộ hợp đồng nghiệp vụ.
11. `quality_report` là thực thể riêng có thể kiểm tra nhiều lần. Phiên bản dữ liệu không được sửa checksum sau khi tạo; dữ liệu thay đổi phải tạo phiên bản mới.
12. Không ép thêm kế thừa, thuộc tính đa trị hay liên kết bậc ba nếu nghiệp vụ không có nhu cầu. Đây là ký hiệu Chen ở mức dữ liệu logic, không phải hình class diagram.
