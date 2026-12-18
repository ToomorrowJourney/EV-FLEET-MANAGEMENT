# Bàn giao IFD v1 trước LSTM · 18/12/2026

**READY_FOR_LSTM_OFFLINE.** Admin đã chạy bundle `ifd-cell · proxy-v1` qua Kafka, worker và PostgreSQL trong project Compose riêng. API nội bộ đã đọc cùng dự đoán bằng bearer giới hạn xe, pin và replay. [Minh chứng nghiệm thu](evidence/pre-lstm-ifd-v1.json)

## Nghiệm thu

| Gate | Kết quả | Quan sát |
|---|---|---|
| IFD độc lập và Admin | PASS | Nhập, kiểm tra và công bố 6/6 mẫu trong Edge. Kafka tiếp nhận 6, worker xử lý và đối soát 6, với 0 lỗi, cách ly hoặc tồn đọng. Trình tự nhãn là `NORMAL, NORMAL, ANOMALOUS, ANOMALOUS, NORMAL, NORMAL`. Lọc kết quả và dừng một replay đang chạy đều đạt. |
| Cảnh báo khi receiver tắt | PASS | Policy `cell-episode · 1` mở một đợt sau hai nhãn bất thường và kết thúc sau hai nhãn bình thường. Admin thấy `RESOLVED`, chuyển giao `RETRY` với `FLEET_NETWORK` và biên nhận trống. Kiểm tra PostgreSQL sau đó ghi `DEAD_LETTER` sau 5 lần thử, cùng `delivery_id`. |
| API nội bộ | PASS | Bearer có scope đọc được dự đoán `ANOMALOUS` và khớp ID, nhãn, thời điểm, model và policy với Admin. Truy vấn mặc định trả `MISSING`. Thiếu token trả 401, scope sai xe, pin hoặc replay trả 403. |
| Hồi quy và baseline | PASS | 6/6 unit Python, 20/20 pytest với PostgreSQL và Kafka riêng (14 integration và 6 unit), build và 10/10 test frontend. Ca lỗi suy luận ghi `FAILED`, `predicted_label: null`, `IFD_INFERENCE_ERROR`. |

Phiên nghiệm thu `55eea473-9537-451e-9f32-4793ab0f7ee6` dùng dataset `f5f20362-2583-4a56-9179-04e5e8e737b1`, model `a713e568-b4fa-4934-a759-0360717858cf` và policy `81a4aaa0-b4f3-44ca-b161-6d306c06a51e`. Sáu dự đoán khớp PostgreSQL theo khóa và thời điểm đo UTC. Nút **Xem mẫu** đối chiếu dự đoán `243e9bf5-7a73-432e-8967-b27f7cce40a0` với dòng `csv:5` và ID mẫu nhập trong JSON. Ảnh Edge `ifd-results.png`, `ifd-source-trace.png`, `ifd-outbox.png` và output kiểm thử nằm trong thư mục nghiệm thu cục bộ. [JSON theo phiên](evidence/pre-lstm-ifd-v1.json)

## Baseline đã đóng băng

- Git HEAD `a356b5322b4201da33981d039c65d58778624e75`. Trước nghiệm thu, `git status --short` có bản nháp chưa theo dõi `REPORT/battery/BAO_CAO_TUAN_VA_KICH_BAN.md`. Thay đổi của lượt này gồm công cụ chuẩn bị replay, test trình duyệt, tài liệu và minh chứng.
- Bundle gốc `AI/battery/artifacts/ifd-cell-v1` có `kind=ifd`, profile `DEMO-CELL-V1` và đặc trưng theo thứ tự `voltage_v` (V), `temperature_c` (°C). SHA-256 bundle là `a03a836ba1b1df4db1b4c063a0285fa9844b3c056504ffdff236df2b1e6c3a2f`.
- SHA-256 `split_manifest.parquet` là `1c979ec3458fb34e6479ab6cde03d73a7c7a520e9483a46847fcdf849b5e2aff`. Bản gốc và bản tái tạo trong repo khớp SHA của bundle, split và cả hai tệp chỉ số. Hai config khác đường dẫn `input_dir` và `output_dir`. JSON bàn giao ghi riêng SHA của từng config và manifest.
- Seed PyBaMM `24042`, seed huấn luyện `42`. 19.800 mẫu fit từ 6 xe, 87.205 mẫu validation từ 2 xe và 87.328 mẫu test từ `EV-006`, `EV-007`. F1 bất thường offline của SVM là 0,9794, của Decision Tree, Random Forest và hard voting là 1,0. CSV nghiệm thu gồm sáu mẫu được chọn theo nhãn từ trace test `EV-006/city_drive` với proxy `cooling_failure_proxy`, phục vụ kiểm thử chức năng. Sidecar giữ SHA tệp nguồn, dòng nguồn, `source_sample_id`, `trace_family_id` và thời điểm gốc khi đặt lại trục replay cách nhau một giây. [Cấu hình trong repo](../../AI/battery/configs/ifd_cell.yaml) · [Chỉ số offline](../../AI/battery/evaluation/metrics.json)

## Chạy lại trong project riêng

Từ gốc repo với PowerShell 7, chuẩn bị Python theo README và một module Playwright dùng được với Microsoft Edge. `EV_PLAYWRIGHT_MODULE` có thể trỏ đến module cục bộ. Bundle nằm ở đường dẫn dưới đây. Nếu cần tái tạo, dùng lệnh sinh dữ liệu và huấn luyện trong tài liệu kiến trúc với thư mục output mới, rồi đối chiếu SHA trước khi đăng ký cùng version. [Huấn luyện và phục vụ IFD](ARCHITECTURE.md#huấn-luyện-và-phục-vụ-ifd)

```powershell
$project = "ifd-v1-acceptance-" + [guid]::NewGuid().ToString("N").Substring(0,8)
$out = ".battery-workspace/$project"
$bundle = "AI/battery/artifacts/ifd-cell-v1"
$py = ".\.venv\Scripts\python.exe"
New-Item -ItemType Directory -Path $out | Out-Null
$demoEnv = "$out/compose.env"
@"
EV_MODE=demo
EV_DB_IMAGE=postgres:16.16
EV_TIMESCALE=false
EV_DB_PORT=58546
EV_KAFKA_PORT=59592
EV_API_PORT=58500
EV_FLEET_PORT=58501
EV_PUBLIC_ORIGIN=http://localhost:58500
EV_DEV_ORIGIN=
EV_COOKIE_SECURE=false
EV_APP_IMAGE=${project}:local
EV_COMPOSE_FLEET_URL=http://127.0.0.1:1/api/v1/fleet/battery-events
"@ | Set-Content -Encoding utf8 -LiteralPath $demoEnv
$dc = @("compose", "-p", $project, "--env-file", $demoEnv)
docker @dc config --quiet
docker @dc build api
docker @dc up -d --no-build --wait --wait-timeout 120 api jobs replay consumer outbox

$env:EV_ADMIN_USERNAME = "ifd-demo"
$env:EV_ADMIN_PASSWORD = [guid]::NewGuid().ToString("N")
docker @dc exec -T -e EV_ADMIN_PASSWORD api python -m ev_battery db bootstrap-admin --username $env:EV_ADMIN_USERNAME
docker @dc exec -T api python -m ev_battery db seed-demo --username $env:EV_ADMIN_USERNAME --vehicles 3
$apiId = docker @dc ps -q api
docker cp $bundle "${apiId}:/tmp/ifd-cell-v1"
docker @dc exec -T api python -m ev_battery ml register --username $env:EV_ADMIN_USERNAME --bundle /tmp/ifd-cell-v1 --version proxy-v1

$env:EV_IFD_READER_TOKEN = [guid]::NewGuid().ToString("N")
$env:EV_IFD_DEVICE_ONLY_TOKEN = [guid]::NewGuid().ToString("N")
$env:EV_SERVICE_TOKEN = $env:EV_IFD_READER_TOKEN
docker @dc exec -T -e EV_SERVICE_TOKEN api python -m ev_battery db service --name ifd-reader --vehicles DEMO-EV-001 --batteries DEMO-BAT-001 --allow-replay
$env:EV_SERVICE_TOKEN = $env:EV_IFD_DEVICE_ONLY_TOKEN
docker @dc exec -T -e EV_SERVICE_TOKEN api python -m ev_battery db service --name ifd-device-only --vehicles DEMO-EV-001 --batteries DEMO-BAT-001
Remove-Item Env:EV_SERVICE_TOKEN

$env:PYTHONPATH = "BACKEND/battery/src;AI/battery/src"
$env:EV_BROWSER_ORIGIN = "http://localhost:58500"
$env:EV_IFD_ACCEPTANCE_DIR = $out
& $py BACKEND/battery/tools/prepare-ifd-acceptance.py --bundle $bundle --output $out
node FRONTEND/tests/battery.ifd.e2e.cjs
```

Bộ test tự tạo nguồn mô phỏng có provenance từ sidecar rồi thao tác bằng Admin ở `/#/battery`. Nó chọn cặp `DEMO-EV-001` / `DEMO-BAT-001`, bundle IFD và policy demo. JSON và ảnh mới nằm trong `$out`. Tốc độ phát 1000 rút ngắn lúc gửi. `event_time` theo thời gian mô phỏng, còn `evaluated_at` ghi thời gian xử lý.

| Lệnh đã chạy | Kết quả |
|---|---|
| `python -m pytest BACKEND/battery/tests/unit` | PASS · 6 ca |
| `BACKEND/battery/tools/test-integration.ps1 -DbPort 58546 -KafkaPort 59592 -Container "${project}-db-1" -Evidence "$out/integration" -Python $py` | PASS · 20 ca. TC-P10 xác nhận thử lại cùng `delivery_id`, một biên nhận MOCK và đối soát PostgreSQL → Parquet → DuckDB trong database test riêng. |
| Từ `FRONTEND`, `npm.cmd run build -- --outDir "../$out/frontend-dist"` và `npm.cmd test` | PASS · build và 10 ca. Build có cảnh báo bundler về directive của `lucide-react`. |
| `node FRONTEND/tests/battery.ifd.e2e.cjs` | PASS · Edge headless, Admin, truy nguồn, lọc, dừng replay, outbox và bearer. |
| `git diff --check` | PASS |

Trong lượt nghiệm thu, `$py` trỏ tới `../ev_battery_platform/.venv/Scripts/python.exe` với các phiên bản thư viện khớp bundle. Khi chạy integration, đặt `$env:EV_FLEET_URL` là URL loopback của receiver test đang tắt. Sau khi xem kết quả, `docker @dc stop` dừng riêng project nghiệm thu và giữ volume để mở lại.

## Hợp đồng đọc dành cho Hiếu

Base URL demo là `http://localhost:58500`. Endpoint `GET /api/v1/internal/battery-assessments` dùng header `Authorization: Bearer <SERVICE_TOKEN>`. Cặp ID `DEMO-EV-001` / `DEMO-BAT-001` thuộc danh mục demo. Quyền demo giới hạn đúng cặp đó và cho phép replay. ID nguồn PyBaMM được lưu để truy vết riêng.

Dùng URL trong output mới để lấy lại mẫu bất thường đã đối chiếu. Tham số `to` đặt điểm cuối cửa sổ ngay sau mẫu đó và `limit=1` lấy mẫu mới nhất trong cửa sổ.

```powershell
$run = Get-Content -Raw "$out/ifd-browser.json" | ConvertFrom-Json
$headers = @{ Authorization = "Bearer $env:EV_IFD_READER_TOKEN" }
Invoke-RestMethod -Headers $headers -Uri "$env:EV_BROWSER_ORIGIN$($run.internal.success.request)"
Invoke-RestMethod -Headers $headers -Uri "$env:EV_BROWSER_ORIGIN$($run.internal.default_query.request)"
```

Ví dụ HTTP 200, trích các trường chính từ phản hồi đã chạy.

```json
{
  "items": [
    {
      "prediction_id": "243e9bf5-7a73-432e-8967-b27f7cce40a0",
      "run_id": "55eea473-9537-451e-9f32-4793ab0f7ee6",
      "vehicle_id": "DEMO-EV-001",
      "battery_id": "DEMO-BAT-001",
      "event_time": "2026-12-18T09:25:29.022086Z",
      "model_version_id": "a713e568-b4fa-4934-a759-0360717858cf",
      "policy_version_id": "81a4aaa0-b4f3-44ca-b161-6d306c06a51e",
      "source_type": "SIMULATED",
      "is_replay": true,
      "inference_status": "SUCCESS",
      "predicted_label": "ANOMALOUS"
    }
  ],
  "data_status": "FRESH",
  "as_of": "2026-12-18T09:25:29.609969Z"
}
```

Truy vấn mặc định cùng cặp ID trả HTTP 200 với `items: []`, `next_cursor: null`, `data_status: MISSING`. Tham số `include_replay=true` cần quyền replay. Phân biệt mẫu mô phỏng bằng `source_type=SIMULATED` và `is_replay=true`. `data_status` cho biết độ mới và khả dụng trong phạm vi truy vấn. `FRESH` còn trong hạn, `STALE` đã cũ, `MISSING` thiếu dữ liệu, `INVALID` có dữ liệu nhưng thiếu đánh giá thành công. Đọc `predicted_label` cùng `inference_status` của từng mẫu. [Request, response và mã lỗi đã chạy](evidence/pre-lstm-ifd-v1.json) · [Hợp đồng API](openapi/CONTRACT.md)

Mốc tích hợp tiếp theo cần Hiếu xác nhận ánh xạ ID xe/pin thật, cấp service identity phù hợp và chạy thử ở dịch vụ đội xe. Mốc này độc lập với bắt đầu LSTM offline. Tệp dữ liệu, bundle, ảnh chạy và thông tin xác thực của demo nằm cục bộ.
