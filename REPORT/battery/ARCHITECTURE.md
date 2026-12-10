# Phân hệ pin trong EV Fleet Management

## Phạm vi hệ thống

Giao diện dùng chung của repo mở phân hệ pin tại **Phân tích pin**. Vai trò Quản lý và Quản trị trong kịch bản đội xe có thể mở màn hình. Phiên quản trị phía FastAPI kiểm tra quyền thực tế trên từng thao tác. Đề xuất điều phối, chuyến, phân công và phiếu bảo trì của bản FE hiện tại vẫn đi qua lớp nghiệp vụ mô phỏng trong trình duyệt. Phân hệ pin có dữ liệu vận hành riêng trên PostgreSQL và Kafka. Hợp đồng chuyển giao đội xe đã thử với bộ nhận MOCK, có biên nhận bền vững.

```mermaid
flowchart LR
  QTV[React trong FRONTEND] -->|HTTPS hoặc localhost demo| API[FastAPI]
  API --> Job[Job nhập và replay]
  API --> PG[(PostgreSQL)]
  Job --> Silver[Parquet chuẩn hóa]
  Job --> Kafka[Kafka]
  Kafka --> Worker[Consumer và IFD]
  Worker --> PG
  PG --> Outbox[Worker chuyển cảnh báo]
  Outbox --> Fleet[Bộ nhận đội xe MOCK]
  PG --> Snapshot[Snapshot Parquet theo run]
  Snapshot --> D[(DuckDB và mart)]
```

| Đường dẫn | Vai trò |
|---|---|
| `FRONTEND/src/battery/` | Phiên thật của phần pin, dữ liệu, job/quality report, tạo và dừng replay, đánh giá, cách ly và receipt. |
| `BACKEND/battery/` | FastAPI, xác thực, worker, API dịch vụ, chính sách cảnh báo và CLI. |
| `DATABASE/battery/` | SQL gốc, migration bổ sung, từ điển và mapping. |
| `DATABASE/warehouse/battery/` | Mô hình chiều, mart và SQL đối soát DuckDB. |
| `AI/battery/` | Huấn luyện, IFD runtime, cấu hình và bằng chứng đánh giá. |
| `SIMULATOR/battery/` | PyBaMM, chẩn đoán tham số, plugin tạo baseline, aging và fault proxy. |
| `DATA/battery/` | Dữ liệu đầu vào và bản sinh cục bộ. Dung lượng lớn được tách khỏi Git. |

Docker Compose dùng cùng một image phục vụ React đã build, API và các worker. Trong development, Vite proxy `/api/v1` tới FastAPI. Bảng điều hành và API cùng origin trên bản Compose.

## Database nghiệp vụ

Gói SQL gốc giữ 3 bảng tham chiếu trong `ev_shared` và 18 bảng nghiệp vụ trong `ev_battery`. Migration bổ sung phiên máy chủ, giới hạn đăng nhập, định danh dịch vụ, đếm Kafka và phục hồi job. Runner ghi tên migration cùng SHA-256, chạy có advisory lock và từ chối gán lịch sử cho schema có sẵn khi thiếu bằng chứng đối chiếu. Chủ DB xử lý migration. Role chạy app được cấp các quyền cần cho API và worker. Tài khoản, xe và pin của stack này là danh mục demo được tạo bằng lệnh riêng.

| Nhóm bảng | Khóa và hành vi |
|---|---|
| `ev_shared.app_user`, `vehicle`, `battery` | User UUID. Xe và pin có ID riêng. Pin tham chiếu profile. Cặp xe/pin hợp lệ dùng cho replay được lưu vào snapshot lúc tạo phiên. |
| `battery_profile`, `data_source` | Profile chốt CELL hoặc PACK, chemistry, đặc trưng và dải vận hành. Source chứa mapping, nguồn gốc và revision. Profile được kiểm tra tại lúc tạo nguồn, nhập và phát. |
| `dataset_version`, `quality_report` | Một phiên bản công bố gắn SHA tệp Bronze, mapping và Parquet chuẩn hóa. Worker kiểm tra đủ đặc trưng, kiểu, đơn vị và khử trùng. Chỉ phiên bản có quality report đạt mới được công bố. |
| `model_version`, `policy_version`, `runtime_binding` | Artifact, checksum, nhãn, library version và trạng thái model/policy. Binding tăng revision. Phiên replay chốt ID model và policy để những lần đổi sau không làm sai diễn giải lịch sử. |
| `background_job`, `replay_run`, `idempotency_request` | Job và lần phát là hai tài nguyên. Worker claim bằng khóa và lease. Khóa chống lặp theo user, endpoint và nội dung yêu cầu. |
| `event_registry`, `telemetry`, `prediction` | Sổ sự kiện theo `(run_id,event_id)`. Telemetry lưu thời điểm sự kiện, V/T và dấu truy nguồn. Prediction liên kết sự kiện và version, tách label thành công khỏi trạng thái lỗi. |
| `quarantine_record`, `broker_observation`, `broker_ack`, `event_timing` | Lưu mã lỗi và vị trí Kafka, nhận biết trùng/xung đột, đối chiếu offset và các mốc gửi/commit phục vụ RQ1. |
| `episode_state`, `alert`, `alert_evidence`, `delivery_outbox`, `delivery_attempt` | 2 mẫu bất thường liên tiếp mở một đợt theo policy demo, 2 mẫu bình thường liên tiếp kết thúc. Evidence nối prediction. Outbox ghi kèm cảnh báo trong DB và thử gửi qua HTTP với cùng `delivery_id`. |
| `app_session`, `login_throttle`, `service_identity`, `audit_log` | Mật khẩu Argon2id, mã băm của phiên và CSRF, giới hạn đăng nhập, bearer có phạm vi và audit thao tác. Khóa tài khoản hoặc đổi mật khẩu thu hồi phiên. |

Khi consumer nhận Kafka, chương trình xác minh envelope và profile, tính hash payload, ghi giao dịch DB rồi mới commit offset. Kafka có thể giao lại sự kiện. Cùng khóa và cùng hash giữ một bản ghi logic. Cùng khóa khác hash được ghi nhận xung đột. Độ trễ commit và thời điểm đo được lưu riêng. Migration TimescaleDB chỉ chuyển bảng telemetry thành hypertable khi được cấu hình với image hỗ trợ. Khóa phân vùng thời gian nằm trong khóa vật lý của telemetry, còn khóa logic và quan hệ prediction tiếp tục dùng sổ sự kiện PostgreSQL.

[Từ điển dữ liệu](../../DATABASE/battery/TU_DIEN_DU_LIEU.md) · [Mapping và ràng buộc](../../DATABASE/battery/MAPPING.md)

## Data warehouse và đối soát

| Lớp | Cách lưu và hạt dữ liệu |
|---|---|
| Bronze | Giữ byte tệp nhập theo SHA-256 và ánh xạ nguồn. Kiểu nguồn phân biệt mô phỏng, nguồn công khai hoặc thiết bị. |
| Silver chuẩn hóa | Parquet mẫu hợp lệ theo dòng nguồn với `source_sample_id`, `raw_locator`, `series_id`, đơn vị và đặc trưng. Tệp issues giữ mã lỗi, dòng và report/manifest. |
| Silver snapshot | Export một `run_id` trong giao dịch đọc repeatable-read. Manifest lưu mốc chụp, phase, SHA, số dòng và tên Parquet cho từng dimension/fact. Sau khi viết đủ tệp, đổi tên thư mục staging. |
| Warehouse | `dim_date`, xe, run, model, policy, source version và battery profile. `fact_telemetry` là một mẫu logic hợp lệ. `fact_assessment` là một kết quả đánh giá. `fact_alert` là một đợt, `bridge_alert_evidence` là liên kết riêng. `fact_delivery` là một lần chuyển giao logic, `fact_delivery_attempt` là một lần thử thực tế. |
| Gold | `mart.vehicle_hourly` theo xe, profile, run và giờ đo UTC. `mart.model_hourly` theo model/policy và nguồn. `mart.dataset_quality` lấy báo cáo mới nhất. `mart.delivery_daily` theo đích và ngày tạo thông điệp UTC. |

DuckDB chỉ mở snapshot được chọn và đối soát số hàng từ manifest, Parquet, Silver/Gold. Cảnh báo có nhiều evidence giữ một đợt ở fact. Cảnh báo gửi lại nhiều lần giữ một delivery và nhiều attempt. Snapshot khi còn backlog hoặc outbox chờ là `PARTIAL`. ACK đến sau tạo snapshot mới. Có thể giữ cả bản trước và sau để so sánh. Nếu chuyển thư mục Parquet sang máy khác, chạy `analytics load` lại để DuckDB trỏ đúng vị trí mới.

```powershell
docker compose exec api python -m ev_battery analytics export --run-id RUN_ID --report /storage/reconciliation.json
docker compose exec api python -m ev_battery analytics load --snapshot /storage/warehouse/snapshots/RUN_ID/SNAPSHOT_ID --database /storage/fleet.duckdb
```

[SQL mart](../../DATABASE/warehouse/battery/marts.sql) · [Truy vấn minh họa](../../DATABASE/warehouse/battery/reconcile.sql) · [Đối soát snapshot từ FE tích hợp](evidence/integrated-warehouse.json)

## Huấn luyện và phục vụ IFD

Dữ liệu sinh PyBaMM chuyển về cấp CELL. Bộ train tạo nhãn theo provenance và cửa sổ tác động, kiểm tra waveform giữa các nhóm, chia theo xe và giữ `trace_family_id` chung một tập. Kết quả cố định 6 xe train, 2 validation và 2 test. Dùng 19.800 mẫu fit, đánh giá trên 87.328 mẫu test của 2 xe giữ riêng. Model chỉ nhận `[voltage_v, temperature_c]`. Hệ thống lưu vote SVM, cây quyết định và rừng ngẫu nhiên, rồi dùng đa số để chọn nhãn. K-means dùng để xem cụm dữ liệu trên train. Validation/checksum kiểm tra bundle trước khi đưa vào registry.

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py -m ev_battery data generate --config SIMULATOR/battery/configs/normal.yaml --vehicles 10 --seed 24042 --output DATA/battery/simulation/experiment
& $py -m ev_battery ml train --config AI/battery/configs/ifd_cell.yaml --output AI/battery/artifacts/ifd-cell-regenerated
```

Bộ sinh cần môi trường Python theo `SIMULATOR/battery/requirements-simulation.lock`. CLI ưu tiên `SIMULATOR/battery/.venv` và nhận `--python` để trỏ một interpreter tương thích. Đăng ký phiên bản mới qua `ml register`, sau đó chọn phiên bản đã `VALIDATED` khi phát. Bộ phân loại cố định đi kèm chỉ dùng cho fixture demo. Bản `proxy-v1` là artifact IFD huấn luyện từ các proxy đã kiểm định.

[Model card và bảng chỉ số](../../AI/battery/README.md) · [Ma trận nhầm lẫn](../../AI/battery/evaluation/ifd-confusion-matrices.png) · [Đối chiếu SHA lượt huấn luyện lại trong repo](evidence/ported-training-reproducibility.json)

## Thiết kế API

API dùng JSON và ID UUID cho job, phiên bản, run, prediction và alert. Dữ liệu tệp đi qua multipart. Thời gian có offset và được chuẩn hóa UTC. FE hiển thị giờ Việt Nam. API có mô tả request/response qua Pydantic và OpenAPI, lỗi thường có `code`, `message`, `request_id`. API trả kết quả truy vấn theo ID thật của dịch vụ, tách khỏi các mã xe trong kịch bản đội xe chạy tại trình duyệt.

| Hợp đồng | Hành vi |
|---|---|
| `POST /api/v1/auth/login`, `GET /api/v1/auth/me`, `POST /api/v1/auth/logout` | Phiên server dùng cookie HttpOnly. Yêu cầu ghi kiểm tra CSRF, origin và vai trò. Vai trò demo điều hướng FE. Tài khoản backend cấp quyền thực thi. |
| `/api/v1/sources`, `/api/v1/datasets`, `/api/v1/jobs/{id}` | Quản lý nguồn và ánh xạ. Nhập tệp trả `202` cùng job ID để đọc báo cáo trước khi công bố. Key giống và nội dung khác trả `409`. |
| `/api/v1/replay-runs`, `/api/v1/replay-runs/{id}/stop` | Tạo phát lại theo phiên bản đã công bố và số mẫu dự kiến. Yêu cầu dừng chuyển STOP_REQUESTED trước STOPPED để tác vụ đã gửi có thể tiếp tục được consumer xử lý. |
| `/api/v1/telemetry`, `/api/v1/predictions`, `/api/v1/predictions/{id}/evidence` | Lọc theo xe, pin, run và thời gian. Dùng cursor khi có nhiều trang. Evidence trả vị trí nguồn, phiên bản model/policy và kết quả đo. Đọc replay qua tham số tường minh. |
| `/api/v1/pipeline/status`, `/api/v1/pipeline/metrics`, `/api/v1/quarantine`, `/api/v1/alerts` | Theo dõi sức khỏe worker, kết quả xử lý, mẫu cách ly, đợt cảnh báo và các lần chuyển. |
| `GET /api/v1/internal/battery-assessments` | HTTP bearer theo phạm vi xe/pin/replay. Mặc định đọc dữ liệu thiết bị. Dữ liệu demo đi qua `include_replay=true` khi service có quyền. Trạng thái gồm FRESH, STALE, MISSING và INVALID. |
| `POST /api/v1/fleet/battery-events` (MOCK) | Bên nhận lưu receipt theo `delivery_id`. Trả 201 cho lần đầu, 200 cho lần gửi lại có cùng payload, 409 nếu cùng ID nhưng khác payload. Timeout và lỗi tạm thời được gửi lại theo backoff. |

[OpenAPI phân hệ pin](openapi/battery-api.json) · [OpenAPI bộ nhận](openapi/fleet-mock.json) · [Ví dụ hợp đồng](openapi/CONTRACT.md)

## Kiểm chứng và giới hạn

Repo tích hợp đã chạy 41/41 ca ràng buộc SQL trên PostgreSQL, 20/20 ca hồi quy Python và 10/10 ca nghiệp vụ FE hiện có. Lượt Edge kiểm tra lọc xe, đi tới điều phối, đăng nhập pin, nhập fixture, publish, replay, kết quả, receipt và logout desktop/mobile. Lượt CSV normal độc lập kiểm tra 82.821 dòng và đối soát đủ 50 sự kiện qua model đã huấn luyện. Snapshot từ lần replay giao diện có 6 mẫu đo, một đợt cảnh báo, ba liên kết bằng chứng và một ACK, đối soát khớp trên PostgreSQL, Parquet và DuckDB.

Lượt đo 100 xe trong 15 phút được thực hiện ở nguyên mẫu trước khi chuyển repo. Đã đối soát 90.000/90.000 sự kiện, p95 pipeline 1.437,07 ms và p95 IFD 124,57 ms, với 6 consumer cùng mạng Docker. Repo hiện được kiểm chứng bằng smoke và hồi quy nêu trên. Tập lỗi thực tế, bản XLSX normal gốc, bản LaTeX cập nhật và thông tin Fleet của Hiếu vẫn cần đối chiếu để mở rộng đánh giá.

[Lượt Edge tích hợp](evidence/integrated-browser.json) · [CSV normal với IFD](evidence/integrated-normal.json) · [JUnit](evidence/integrated-pytest.xml) · [Benchmark nguyên mẫu](evidence/benchmark-100-batch-full.json) · [Kiểm kê nguồn](evidence/file_inventory.csv)

