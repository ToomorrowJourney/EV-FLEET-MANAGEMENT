# Từ điển dữ liệu - EV Battery v1.0

Sinh tự động từ PostgreSQL đã tạo thành công. `?` trên hình mapping nghĩa là cho phép NULL.

## 01. HỒ SƠ PIN - `ev_battery.battery_profile`

| Cột | Kiểu dữ liệu | NULL | Mặc định | Khóa |
|---|---|---|---|---|
| profile_id | uuid | Không | gen_random_uuid() | PK |
| profile_code | character varying(100) | Không | - |  |
| description | text | Có | - |  |
| measurement_level | character varying(10) | Không | - |  |
| chemistry | character varying(60) | Không | - |  |
| voltage_unit | character varying(5) | Không | 'V'::character varying |  |
| temperature_unit | character varying(5) | Không | 'C'::character varying |  |
| schema_version | character varying(30) | Không | - |  |
| validation_rules | jsonb | Không | '{}'::jsonb |  |
| is_active | boolean | Không | true |  |
| created_at | timestamp with time zone | Không | now() |  |

## 02. NGUỒN DỮ LIỆU - `ev_battery.data_source`

| Cột | Kiểu dữ liệu | NULL | Mặc định | Khóa |
|---|---|---|---|---|
| source_id | uuid | Không | gen_random_uuid() | PK |
| source_code | character varying(100) | Không | - |  |
| source_name | character varying(200) | Không | - |  |
| source_type | character varying(20) | Không | - |  |
| profile_id | uuid | Không | - | FK |
| mapping_config | jsonb | Không | '{}'::jsonb |  |
| config_revision | integer | Không | 1 |  |
| status | character varying(20) | Không | 'ACTIVE'::character varying |  |
| created_by | uuid | Không | - | FK |
| created_at | timestamp with time zone | Không | now() |  |
| updated_at | timestamp with time zone | Không | now() |  |

## 03. PHIÊN BẢN DỮ LIỆU - `ev_battery.dataset_version`

| Cột | Kiểu dữ liệu | NULL | Mặc định | Khóa |
|---|---|---|---|---|
| dataset_version_id | uuid | Không | gen_random_uuid() | PK |
| source_id | uuid | Không | - | FK |
| profile_id | uuid | Không | - | FK |
| dataset_name | character varying(200) | Không | - |  |
| version_tag | character varying(50) | Không | - |  |
| storage_uri | text | Không | - |  |
| checksum_sha256 | character varying(64) | Không | - |  |
| schema_version | character varying(30) | Không | - |  |
| source_config_snapshot | jsonb | Không | - |  |
| manifest | jsonb | Không | '{}'::jsonb |  |
| status | character varying(20) | Không | 'DRAFT'::character varying |  |
| created_by | uuid | Không | - | FK |
| created_at | timestamp with time zone | Không | now() |  |
| published_at | timestamp with time zone | Có | - |  |

## 04. BÁO CÁO CHẤT LƯỢNG - `ev_battery.quality_report`

| Cột | Kiểu dữ liệu | NULL | Mặc định | Khóa |
|---|---|---|---|---|
| report_id | uuid | Không | gen_random_uuid() | PK |
| dataset_version_id | uuid | Không | - | FK |
| validator_version | character varying(50) | Không | - |  |
| rules_snapshot | jsonb | Không | - |  |
| total_rows | bigint | Không | - |  |
| valid_rows | bigint | Không | - |  |
| invalid_rows | bigint | Không | - |  |
| warning_rows | bigint | Không | 0 |  |
| passed | boolean | Không | - |  |
| details | jsonb | Không | '{}'::jsonb |  |
| checked_at | timestamp with time zone | Không | now() |  |

## 05. PHIÊN BẢN MÔ HÌNH - `ev_battery.model_version`

| Cột | Kiểu dữ liệu | NULL | Mặc định | Khóa |
|---|---|---|---|---|
| model_version_id | uuid | Không | gen_random_uuid() | PK |
| profile_id | uuid | Không | - | FK |
| model_name | character varying(100) | Không | - |  |
| version_tag | character varying(50) | Không | - |  |
| model_kind | character varying(40) | Không | 'IFD_PROTOTYPE'::character varying |  |
| artifact_uri | text | Không | - |  |
| artifact_sha256 | character varying(64) | Không | - |  |
| feature_schema | jsonb | Không | - |  |
| label_mapping | jsonb | Không | - |  |
| training_manifest | jsonb | Không | - |  |
| library_versions | jsonb | Không | - |  |
| status | character varying(20) | Không | 'REGISTERED'::character varying |  |
| created_by | uuid | Không | - | FK |
| created_at | timestamp with time zone | Không | now() |  |

## 06. PHIÊN BẢN CHÍNH SÁCH - `ev_battery.policy_version`

| Cột | Kiểu dữ liệu | NULL | Mặc định | Khóa |
|---|---|---|---|---|
| policy_version_id | uuid | Không | gen_random_uuid() | PK |
| profile_id | uuid | Không | - | FK |
| policy_name | character varying(100) | Không | - |  |
| version_tag | character varying(50) | Không | - |  |
| config | jsonb | Không | - |  |
| status | character varying(20) | Không | 'DRAFT'::character varying |  |
| created_by | uuid | Không | - | FK |
| created_at | timestamp with time zone | Không | now() |  |

## 07. CẤU HÌNH ĐANG CHỌN - `ev_battery.runtime_binding`

| Cột | Kiểu dữ liệu | NULL | Mặc định | Khóa |
|---|---|---|---|---|
| profile_id | uuid | Không | - | PK/FK |
| model_version_id | uuid | Không | - | FK |
| policy_version_id | uuid | Không | - | FK |
| revision | integer | Không | 1 |  |
| changed_by | uuid | Không | - | FK |
| changed_at | timestamp with time zone | Không | now() |  |

## 08. TÁC VỤ NỀN - `ev_battery.background_job`

| Cột | Kiểu dữ liệu | NULL | Mặc định | Khóa |
|---|---|---|---|---|
| job_id | uuid | Không | gen_random_uuid() | PK |
| job_type | character varying(20) | Không | - |  |
| status | character varying(20) | Không | 'PENDING'::character varying |  |
| requested_by | uuid | Không | - | FK |
| dataset_version_id | uuid | Có | - | FK |
| quarantine_id | uuid | Có | - | FK |
| parameters | jsonb | Không | '{}'::jsonb |  |
| progress_percent | numeric(5,2) | Không | 0 |  |
| attempt_count | integer | Không | 0 |  |
| result_uri | text | Có | - |  |
| error_code | character varying(80) | Có | - |  |
| error_message | text | Có | - |  |
| created_at | timestamp with time zone | Không | now() |  |
| started_at | timestamp with time zone | Có | - |  |
| finished_at | timestamp with time zone | Có | - |  |

## 09. PHIÊN PHÁT LẠI - `ev_battery.replay_run`

| Cột | Kiểu dữ liệu | NULL | Mặc định | Khóa |
|---|---|---|---|---|
| run_id | uuid | Không | gen_random_uuid() | PK |
| job_id | uuid | Không | - | FK |
| dataset_version_id | uuid | Không | - | FK |
| source_id | uuid | Không | - | FK |
| profile_id | uuid | Không | - | FK |
| model_version_id | uuid | Không | - | FK |
| policy_version_id | uuid | Không | - | FK |
| rerun_of | uuid | Có | - | FK |
| replay_speed | numeric(8,3) | Không | 1 |  |
| config_snapshot | jsonb | Không | - |  |
| status | character varying(20) | Không | 'CREATED'::character varying |  |
| requested_by | uuid | Không | - | FK |
| created_at | timestamp with time zone | Không | now() |  |
| started_at | timestamp with time zone | Có | - |  |
| ended_at | timestamp with time zone | Có | - |  |

## 10. SỔ SỰ KIỆN - `ev_battery.event_registry`

| Cột | Kiểu dữ liệu | NULL | Mặc định | Khóa |
|---|---|---|---|---|
| run_id | uuid | Không | - | PK/FK |
| event_id | character varying(128) | Không | - | PK |
| source_id | uuid | Không | - | FK |
| profile_id | uuid | Không | - | FK |
| vehicle_id | character varying(64) | Không | - | FK |
| battery_id | character varying(64) | Không | - | FK |
| event_time | timestamp with time zone | Không | - |  |
| source_time_s | double precision | Có | - |  |
| ingested_at | timestamp with time zone | Không | - |  |
| payload_sha256 | character varying(64) | Không | - |  |
| raw_payload | jsonb | Không | - |  |
| processing_status | character varying(20) | Không | 'RECEIVED'::character varying |  |
| processed_at | timestamp with time zone | Có | - |  |

## 11. SỐ ĐO TELEMETRY - `ev_battery.telemetry`

| Cột | Kiểu dữ liệu | NULL | Mặc định | Khóa |
|---|---|---|---|---|
| event_time | timestamp with time zone | Không | - | PK/FK |
| run_id | uuid | Không | - | PK/FK |
| event_id | character varying(128) | Không | - | PK/FK |
| profile_id | uuid | Không | - | FK |
| vehicle_id | character varying(64) | Không | - | FK |
| battery_id | character varying(64) | Không | - | FK |
| voltage_v | double precision | Không | - |  |
| temperature_c | double precision | Không | - |  |
| current_a | double precision | Có | - |  |
| soc_fraction | double precision | Có | - |  |
| quality_flags | jsonb | Không | '{}'::jsonb |  |
| normalization_version | character varying(50) | Không | - |  |
| stored_at | timestamp with time zone | Không | now() |  |

## 12. DỮ LIỆU CÁCH LY - `ev_battery.quarantine_record`

| Cột | Kiểu dữ liệu | NULL | Mặc định | Khóa |
|---|---|---|---|---|
| quarantine_id | uuid | Không | gen_random_uuid() | PK |
| run_id | uuid | Có | - | FK |
| event_id | character varying(128) | Có | - | FK |
| raw_envelope | text | Không | - |  |
| kafka_topic | character varying(200) | Có | - |  |
| kafka_partition | integer | Có | - |  |
| kafka_offset | bigint | Có | - |  |
| error_code | character varying(80) | Không | - |  |
| reason | text | Không | - |  |
| stage | character varying(30) | Không | - |  |
| status | character varying(20) | Không | 'OPEN'::character varying |  |
| details | jsonb | Không | '{}'::jsonb |  |
| created_at | timestamp with time zone | Không | now() |  |
| resolved_at | timestamp with time zone | Có | - |  |

## 13. KẾT QUẢ ĐÁNH GIÁ - `ev_battery.prediction`

| Cột | Kiểu dữ liệu | NULL | Mặc định | Khóa |
|---|---|---|---|---|
| prediction_id | uuid | Không | gen_random_uuid() | PK |
| run_id | uuid | Không | - | FK |
| event_id | character varying(128) | Không | - | FK |
| profile_id | uuid | Không | - | FK |
| vehicle_id | character varying(64) | Không | - | FK |
| battery_id | character varying(64) | Không | - | FK |
| model_version_id | uuid | Không | - | FK |
| attempt_no | integer | Không | 1 |  |
| input_snapshot | jsonb | Không | - |  |
| processing_status | character varying(20) | Không | - |  |
| predicted_label | character varying(20) | Có | - |  |
| model_votes | jsonb | Không | '{}'::jsonb |  |
| reason_code | character varying(80) | Có | - |  |
| inference_ms | numeric(14,3) | Có | - |  |
| evaluated_at | timestamp with time zone | Không | now() |  |

## 14. CẢNH BÁO - `ev_battery.alert`

| Cột | Kiểu dữ liệu | NULL | Mặc định | Khóa |
|---|---|---|---|---|
| alert_id | uuid | Không | gen_random_uuid() | PK |
| run_id | uuid | Không | - | FK |
| profile_id | uuid | Không | - | FK |
| vehicle_id | character varying(64) | Không | - | FK |
| battery_id | character varying(64) | Không | - | FK |
| policy_version_id | uuid | Không | - | FK |
| alert_code | character varying(80) | Không | - |  |
| severity | character varying(20) | Không | - |  |
| technical_status | character varying(20) | Không | 'OPEN'::character varying |  |
| opened_at | timestamp with time zone | Không | now() |  |
| last_seen_at | timestamp with time zone | Không | now() |  |
| resolved_at | timestamp with time zone | Có | - |  |

## 15. BẰNG CHỨNG CẢNH BÁO - `ev_battery.alert_evidence`

| Cột | Kiểu dữ liệu | NULL | Mặc định | Khóa |
|---|---|---|---|---|
| alert_id | uuid | Không | - | PK/FK |
| prediction_id | uuid | Không | - | PK/FK |
| run_id | uuid | Không | - | FK |
| profile_id | uuid | Không | - | FK |
| vehicle_id | character varying(64) | Không | - | FK |
| battery_id | character varying(64) | Không | - | FK |
| linked_at | timestamp with time zone | Không | now() |  |

## 16. THÔNG ĐIỆP CHUYỂN GIAO - `ev_battery.delivery_outbox`

| Cột | Kiểu dữ liệu | NULL | Mặc định | Khóa |
|---|---|---|---|---|
| delivery_id | uuid | Không | gen_random_uuid() | PK |
| alert_id | uuid | Không | - | FK |
| destination | character varying(100) | Không | 'FLEET'::character varying |  |
| payload | jsonb | Không | - |  |
| status | character varying(20) | Không | 'PENDING'::character varying |  |
| attempt_count | integer | Không | 0 |  |
| next_attempt_at | timestamp with time zone | Không | now() |  |
| locked_until | timestamp with time zone | Có | - |  |
| last_error | text | Có | - |  |
| receipt_reference | character varying(200) | Có | - |  |
| created_at | timestamp with time zone | Không | now() |  |
| acknowledged_at | timestamp with time zone | Có | - |  |

## 17. LẦN THỬ GỬI - `ev_battery.delivery_attempt`

| Cột | Kiểu dữ liệu | NULL | Mặc định | Khóa |
|---|---|---|---|---|
| delivery_id | uuid | Không | - | PK/FK |
| attempt_no | integer | Không | - | PK |
| started_at | timestamp with time zone | Không | now() |  |
| finished_at | timestamp with time zone | Không | - |  |
| outcome | character varying(25) | Không | - |  |
| http_status | smallint | Có | - |  |
| response_metadata | jsonb | Không | '{}'::jsonb |  |
| error_message | text | Có | - |  |

## 18. NHẬT KÝ KIỂM TOÁN - `ev_battery.audit_log`

| Cột | Kiểu dữ liệu | NULL | Mặc định | Khóa |
|---|---|---|---|---|
| audit_id | uuid | Không | gen_random_uuid() | PK |
| actor_kind | character varying(10) | Không | - |  |
| actor_user_id | uuid | Có | - | FK |
| action | character varying(100) | Không | - |  |
| resource_type | character varying(100) | Không | - |  |
| resource_id | text | Không | - |  |
| request_id | character varying(128) | Có | - |  |
| before_data | jsonb | Có | - |  |
| after_data | jsonb | Có | - |  |
| occurred_at | timestamp with time zone | Không | now() |  |

## 19. TÀI KHOẢN DÙNG CHUNG - `ev_shared.app_user`

| Cột | Kiểu dữ liệu | NULL | Mặc định | Khóa |
|---|---|---|---|---|
| user_id | uuid | Không | gen_random_uuid() | PK |
| username | character varying(100) | Không | - |  |
| display_name | character varying(200) | Không | - |  |
| role_code | character varying(20) | Không | - |  |
| is_active | boolean | Không | true |  |
| created_at | timestamp with time zone | Không | now() |  |

## 20. XE DÙNG CHUNG - `ev_shared.vehicle`

| Cột | Kiểu dữ liệu | NULL | Mặc định | Khóa |
|---|---|---|---|---|
| vehicle_id | character varying(64) | Không | - | PK |
| display_name | character varying(200) | Không | - |  |
| status | character varying(20) | Không | 'ACTIVE'::character varying |  |
| created_at | timestamp with time zone | Không | now() |  |

## 21. PIN DÙNG CHUNG - `ev_shared.battery`

| Cột | Kiểu dữ liệu | NULL | Mặc định | Khóa |
|---|---|---|---|---|
| battery_id | character varying(64) | Không | - | PK |
| display_name | character varying(200) | Không | - |  |
| profile_id | uuid | Không | - | FK |
| status | character varying(20) | Không | 'ACTIVE'::character varying |  |
| created_at | timestamp with time zone | Không | now() |  |
