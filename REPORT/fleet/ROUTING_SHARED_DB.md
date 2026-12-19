# Điều phối đội xe và PostgreSQL dùng chung

Lát cắt này thực hiện tạo nhiệm vụ, lập phương án, đánh giá khả thi và phân công theo mục 2.3, BR-05, FR-02, FR-05–FR-08, FR-11–FR-12 và Bảng 4.7 của PDF **[HK261][ĐACN] Phân hệ quản lý đội xe**. Điểm sạc lấy từ danh mục mô phỏng của đề tài theo mục 1.3. Quản lý xác nhận quyết định phân công.

## Thử trên giao diện

1. Chọn vai trò **Quản lý** ở giao diện demo. Vào **Nhiệm vụ vận tải → Tạo nhiệm vụ** hoặc **Điều phối chuyến**. Đăng nhập bằng tài khoản backend có quyền `MANAGER`.
2. Nhập tên nhiệm vụ, khung giờ Việt Nam và thời gian phục vụ. Trong chế độ **Mô phỏng**, gõ **Kho** và **giao**, rồi chọn kết quả ở từng ô. Chọn đi thẳng hoặc ghé một điểm sạc.
3. Chọn **Xe mô phỏng 001** và **Tài xế mô phỏng 001**. Bật **Cho phép dùng đánh giá pin từ replay mô phỏng** khi đã chạy một replay gần đây trên đúng cặp xe–pin. Truy vấn mặc định chỉ xét nguồn thiết bị. Giao diện hiển thị riêng chất lượng dữ liệu, nhãn IFD và thời điểm đo.
4. Chọn **Xem tuyến**. Quãng đường và thời gian lái hiển thị theo chặng. Giờ đến và hoàn tất tính thêm thời gian phục vụ và nạp. Sửa biểu mẫu sẽ xóa kết quả xem tuyến cũ. **Lưu nháp** vẫn dùng được khi còn thiếu điều kiện.
5. Mở nháp từ **Nhiệm vụ đã lưu** sau khi tải lại trang. Khi có phương án đạt, chọn **Xác nhận phân công**. Backend kiểm tra lại trước khi ghi lịch và trạng thái trong cùng giao dịch.

| Kịch bản mock | Lái dự kiến | Kết quả theo fixture năng lượng |
| --- | --- | --- |
| Đi thẳng | 45 km / 60 phút | Tiêu thụ 9 kWh, đến điểm giao còn 11,4 kWh. Phục vụ 5 phút ở mỗi đầu cho tổng thời gian 70 phút. |
| Ghé điểm sạc gần | 20 km / 30 phút, sau đó 90 km / 70 phút | Đến điểm sạc còn 16,4 kWh. Nạp 8,4 kWh với 30 kW trong 16 phút 48 giây. Đến điểm giao còn 6,8 kWh. |
| Ghé điểm sạc xa | Chặng đầu 70 km / 70 phút | Đến điểm sạc dự kiến còn 6,4 kWh, thấp hơn dự trữ 6,8 kWh. Dừng kiểm tra trước bước nạp. |

Fixture PACK có $E_{full}=34$ kWh, SoC 60%, dự trữ 20%, giới hạn nạp 80% và tiêu hao tham chiếu 0,2 kWh/km. Năng lượng đầu chuyến là $E_{full}\times SoC$. Khi nguồn có năng lượng danh định và SoH, backend tính $E_{full}=E_{nominal}\times SoH$ một lần. Mỗi chặng trừ tiêu thụ và kiểm tra dự trữ trước khi tính mức nạp tại điểm sạc. Dữ liệu PACK và đánh giá IFD của CELL có nguồn riêng. PACK demo dùng fixture có đánh dấu. `VERIFIED_PACK` phải có số liệu hợp lệ trong 5 phút gần nhất.

## Dữ liệu và quyền ghi

| Schema | Bảng và chủ ghi |
| --- | --- |
| `ev_shared` | Dùng `vehicle` và `battery` với mã ký tự tối đa 64, `app_user` với UUID. Xác thực hiện có quản lý tài khoản và phiên. Fleet Manager ghi `vehicle_battery_installation` qua API. |
| `ev_battery` | Phân hệ pin sở hữu telemetry, replay, dự đoán, model, policy, alert và outbox. Fleet nhận UUID dự đoán qua API bearer giới hạn xe, pin và replay. |
| `ev_fleet` | Fleet ghi `task`, `route_plan`, `route_stop`, `work_shift` và `assignment`. Nguồn quản trị cấp `vehicle_operation`, `pack_snapshot` và `charging_point`. |

~~~mermaid
erDiagram
    VEHICLE ||--o{ INSTALLATION : "lắp"
    BATTERY ||--o{ INSTALLATION : "có lịch sử"
    INSTALLATION ||--o{ PACK_SNAPSHOT : "đo năng lượng"
    APP_USER ||--o{ WORK_SHIFT : "lái trong ca"
    VEHICLE ||--o{ WORK_SHIFT : "tham gia ca"
    APP_USER ||--o{ TASK : "tạo"
    TASK ||--|{ ROUTE_PLAN : "có phiên bản"
    ROUTE_PLAN ||--|{ ROUTE_STOP : "xếp thứ tự"
    CHARGING_POINT o|--o{ ROUTE_STOP : "điểm sạc"
    TASK ||--o| ASSIGNMENT : "được xác nhận"
    WORK_SHIFT ||--o{ ASSIGNMENT : "phủ lịch"
    ROUTE_PLAN ||--o{ ASSIGNMENT : "dùng phương án"
    INSTALLATION ||--o{ ASSIGNMENT : "xác định xe và pin"
    PACK_SNAPSHOT ||--o{ ASSIGNMENT : "căn cứ năng lượng"
~~~

- Khoảng lắp là $[từ, đến)$, dùng `timestamptz`. Hai ràng buộc GiST theo xe và pin chặn hiệu lực chồng nhau. Tháo/lắp cùng giao dịch và lưu người ghi, thời điểm, tham chiếu. Tra đánh giá theo thời điểm đo sẽ lọc đúng khoảng lắp. Replay giữ nguồn và đồng hồ kịch bản. [Ràng buộc khoảng PostgreSQL](https://www.postgresql.org/docs/16/rangetypes.html)
- Ca và phân công chặn chồng lịch độc lập theo xe và tài xế. Phân công tham chiếu phương án, ca, cặp lắp và snapshot năng lượng. Bản ghi kèm lịch theo chặng, UUID đánh giá pin, thời điểm mẫu, cờ replay và người xác nhận. Xác nhận lại cùng phương án, xe và tài xế trả bản ghi đã có.
- Migration owner tạo schema và cấp quyền. Cùng tiến trình FastAPI dùng chung xác thực. Kho lưu Fleet dùng role và DSN riêng trong cùng database, chỉ đọc các cột danh mục cần thiết. Fleet lấy đánh giá bằng bearer của API pin. Mật khẩu băm và phiên thuộc quyền luồng xác thực hiện có.
- Dữ liệu nhiệm vụ lưu `place_id`, khung giờ, thứ tự điểm nhận/sạc/giao, ID điểm sạc do nhóm cung cấp và nguồn, phiên bản phương án. Lịch trình và kWh lưu cho phương án mock. Google hiển thị địa điểm, quãng đường và thời gian trong danh sách xem trước có attribution. [Chính sách Places](https://developers.google.com/maps/documentation/places/web-service/policies) · [Chính sách Routes](https://developers.google.com/maps/documentation/routes/policies)

| Hiển thị | Khóa dùng trong backend |
| --- | --- |
| Xe mô phỏng 001 / Cell mô phỏng 001 | `DEMO-EV-001` / `DEMO-BAT-001`. Seed thiết lập lần lắp từ thời điểm hiện tại. |
| Quản lý đội xe mô phỏng / Tài xế mô phỏng 001 | UUID tài khoản `fleet-demo-manager` và `fleet-demo-driver` trong `ev_shared.app_user`. |
| Xe FE demo `veh-01`…`veh-06`, mã `EV-01`…`EV-06` | Chưa có mapping xác nhận sang PK PostgreSQL. |
| Pin FE demo `pack-01`…`pack-09`, mã `PIN-001`…`PIN-009` | Chưa có mapping xác nhận sang PK PostgreSQL. |
| FE demo `manager`, `driver-01`…`driver-06`, `tech-01`, `tech-02`, `admin` | Chưa có mapping xác nhận sang UUID của backend. |

## Hợp đồng HTTP

Swagger tại **/docs** có nhóm **Điều phối đội xe**. Fleet dùng cookie của `MANAGER`. POST yêu cầu `Origin` đúng cấu hình và `X-CSRF-Token` từ phiên login. Nhiệm vụ có phạm vi theo người tạo. Lỗi HTTP trả `code`, `message`, `request_id`. Lỗi nhà cung cấp khi xem tuyến có `route: null` và mã lý do.

| Tuyến dưới /api/v1 | Chức năng |
| --- | --- |
| `GET /fleet/catalog` | Nguồn tuyến hiện tại, xe, tài xế và điểm sạc |
| `POST /fleet/places/autocomplete` | Gợi ý theo truy vấn 2–100 ký tự |
| `POST /fleet/routes/preview` | Tổng quãng đường, thời gian lái, danh sách chặng và kiểm tra điều kiện |
| `GET, POST /fleet/tasks` | Liệt kê và tạo nháp |
| `GET /fleet/tasks/{task_id}` | Đọc nhiệm vụ và phân công đã lưu |
| `POST /fleet/tasks/{task_id}/confirm` | Kiểm tra lại và ghi phân công |
| `POST /fleet/shifts` | Tạo ca theo ID xe và UUID tài xế |
| `POST /fleet/vehicles/{vehicle_id}/installation` | Ghi việc thay hoặc tháo pin. Gửi rõ `battery_id: null` để tháo. |
| `GET /fleet/vehicles/{vehicle_id}/battery-assessment` | Tra cặp lắp theo `at` hoặc hiện tại. `include_replay=true` dành cho demo/test. |
| `GET /internal/battery-assessments` | API pin hiện có. Fleet gọi bằng bearer riêng và cặp ID đã tra. |

Ví dụ body gửi `POST /api/v1/fleet/routes/preview` sau khi đăng nhập. Đổi khung giờ theo ca đang hoạt động.

~~~json
{
  "provider": "mock",
  "charging_point_id": "demo-charge-near",
  "task": {
    "title": "Giao thiết bị",
    "pickup_place_id": "demo-pickup",
    "delivery_place_id": "demo-delivery",
    "starts_at": "2026-12-19T10:00:00+07:00",
    "ends_at": "2026-12-19T13:00:00+07:00",
    "pickup_service_min": 5,
    "delivery_service_min": 5
  }
}
~~~

Ví dụ trả 110.000 m, 6.000 giây, hai chặng và `CANDIDATE_REQUIRED`. Thêm `candidate` với `vehicle_id`, `driver_id` từ catalog và `include_replay` để kiểm tra phân công. Lưu nháp bằng payload trên. Xác nhận gửi `plan_id`, `vehicle_id`, `driver_id` và `include_replay`.

## Chạy lại bằng Compose

### Mở bản demo đã nghiệm thu trên máy này

Stack `fleet-routing-738ef6` phục vụ [Điều phối chuyến](http://localhost:58600/#/dispatch) và [Swagger](http://localhost:58600/docs). Dùng tài khoản `fleet-demo-manager` và mật khẩu đã cấp khi seed stack. Trong **Nhiệm vụ đã lưu**, mở dòng **Đã phân công** để xem lịch đã ghi. Kết quả `FRESH` trong ảnh thuộc thời điểm nghiệm thu. Để xác nhận một nhiệm vụ mới qua replay, cần mẫu mới và khung giờ còn trống trong ca.

Có thể kiểm tra trạng thái stack hiện có từ gốc repo bằng các lệnh chỉ đọc sau.

~~~powershell
$dc = @('compose','-p','fleet-routing-738ef6','--env-file','.battery-workspace/fleet-routing-738ef6/compose.env')
docker @dc ps -a
docker @dc exec -T db psql -X -U battery_owner -d battery -c 'SELECT name,sha256,applied_at FROM public.battery_migration ORDER BY applied_at'
~~~

Trên máy nghiệm thu, mật khẩu demo của quản lý nằm ở biến `EV_FLEET_MANAGER_PASSWORD` trong tệp cục bộ `.battery-workspace/fleet-routing-738ef6/test-secrets.env`. Tệp này thuộc danh sách bỏ qua của Git.

### Dựng một môi trường nghiệm thu mới

Chạy từ gốc repo với PowerShell 7. Ví dụ dưới dùng cổng riêng cho môi trường mới. Nếu một cổng đang bận, đổi biến tương ứng ở đầu đoạn lệnh.

~~~powershell
$project = 'fleet-routing-' + [guid]::NewGuid().ToString('N').Substring(0, 8)
$apiPort = 58700
$dbPort = 58746
$kafkaPort = 59792
$origin = "http://localhost:$apiPort"
$out = ".battery-workspace/$project"
New-Item -ItemType Directory -Path $out | Out-Null
$testEnv = "$out/compose.env"
$reader = [guid]::NewGuid().ToString('N')
@"
EV_MODE=demo
EV_DB_PORT=$dbPort
EV_KAFKA_PORT=$kafkaPort
EV_API_PORT=$apiPort
EV_PUBLIC_ORIGIN=$origin
EV_APP_IMAGE=$($project):test
EV_COMPOSE_FLEET_URL=http://127.0.0.1:1/api/v1/fleet/battery-events
FLEET_ROUTING_PROVIDER=mock
GOOGLE_MAPS_SERVER_API_KEY=
EV_FLEET_BATTERY_READ_TOKEN=$reader
"@ | Set-Content -LiteralPath $testEnv -Encoding utf8NoBOM
$dc = @('compose', '-p', $project, '--env-file', $testEnv)
docker @dc config --quiet
docker @dc build api
docker @dc up -d --no-build --wait --wait-timeout 120 api jobs replay consumer outbox

$env:EV_ADMIN_USERNAME = 'fleet-test-admin'
$env:EV_ADMIN_PASSWORD = Read-Host 'Mật khẩu Admin từ 12 ký tự' -MaskInput
$env:EV_FLEET_MANAGER_PASSWORD = Read-Host 'Mật khẩu Manager từ 12 ký tự' -MaskInput
docker @dc exec -T -e EV_ADMIN_PASSWORD api python -m ev_battery db bootstrap-admin --username $env:EV_ADMIN_USERNAME
docker @dc exec -T api python -m ev_battery db seed-demo --username $env:EV_ADMIN_USERNAME --vehicles 3
docker @dc run --rm --no-deps -T -e EV_FLEET_MANAGER_PASSWORD migrate python -m ev_battery fleet seed-demo
$env:EV_SERVICE_TOKEN = $reader
docker @dc exec -T -e EV_SERVICE_TOKEN api python -m ev_battery db service --name fleet-reader --vehicles DEMO-EV-001 --batteries DEMO-BAT-001 --allow-replay
Remove-Item Env:EV_SERVICE_TOKEN
~~~

Mở `/#/dispatch` trên origin vừa cấu hình và dùng `fleet-demo-manager` với mật khẩu vừa đặt. Ca fixture dài 8 giờ từ lần seed đầu. Khi hết, tạo ca mới bằng API `POST /fleet/shifts`. Seed lặp lại dùng cùng bản ghi. [Hướng dẫn tạo đánh giá demo bằng replay IFD](../battery/PRE_LSTM_HANDOFF.md)

Chạy Edge headless theo lệnh dưới sau khi cài Playwright. Đặt `EV_PLAYWRIGHT_MODULE` nếu module ở ngoài repo. Test IFD chuẩn bị bản ghi dataset cho test Fleet.

~~~powershell
$py = '.\.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $py)) { $py = '..\ev_battery_platform\.venv\Scripts\python.exe' }
$env:PYTHONPATH = 'BACKEND/battery/src;AI/battery/src'
$env:EV_BROWSER_ORIGIN = $origin
$env:EV_IFD_ACCEPTANCE_DIR = "$out/ifd"
$env:EV_FLEET_TEST_DIR = $out
$env:EV_IFD_READER_TOKEN = $reader
$env:EV_IFD_DEVICE_ONLY_TOKEN = [guid]::NewGuid().ToString('N')
$env:EV_SERVICE_TOKEN = $env:EV_IFD_DEVICE_ONLY_TOKEN
docker @dc exec -T -e EV_SERVICE_TOKEN api python -m ev_battery db service --name ifd-device-only --vehicles DEMO-EV-001 --batteries DEMO-BAT-001
Remove-Item Env:EV_SERVICE_TOKEN
$bundle = 'AI/battery/artifacts/ifd-cell-v1'
$apiId = docker @dc ps -q api
docker cp $bundle "$($apiId):/tmp/ifd-cell-v1"
docker @dc exec -T api python -m ev_battery ml register --username $env:EV_ADMIN_USERNAME --bundle /tmp/ifd-cell-v1 --version proxy-v1
& $py BACKEND/battery/tools/prepare-ifd-acceptance.py --bundle $bundle --output $env:EV_IFD_ACCEPTANCE_DIR
node FRONTEND/tests/battery.ifd.e2e.cjs
node FRONTEND/tests/fleet-routing.e2e.cjs

& BACKEND/battery/tools/test-integration.ps1 -DbPort $dbPort -KafkaPort $kafkaPort -Container "$project-db-1" -Evidence "$out/integration" -Python $py
$env:EV_MODE = 'test'
$env:EV_MIGRATION_DSN = "postgresql://battery_owner:battery-owner-local@127.0.0.1:$dbPort/battery"
& $py BACKEND/battery/tools/check-fleet-shared-db.py
& $py -m ev_battery openapi --output "$out/openapi.json"

Push-Location FRONTEND
npm.cmd run build
npm.cmd test
Pop-Location
git diff --check
~~~

### Kiểm thử nâng cấp

Runner kiểm tra checksum lịch sử và áp dụng migration còn thiếu. Sao lưu một DB test có lịch sử pin bằng `pg_dump -Fc`, rồi restore vào database biệt lập `fleet_upgrade_copy` bằng `pg_restore --no-owner --no-privileges`. Kiểm tra danh mục khóa và `public.battery_migration` trước khi nâng cấp. So sánh đếm dòng, fingerprint theo dòng của `prediction`, `telemetry` và checksum migration cũ trước và sau. Bản dump có thể restore vào database kiểm thử khác để quay lại trạng thái trước khi nâng cấp. Lịch sử lắp mới bắt đầu tại thời điểm ghi nhận.

~~~powershell
$history = docker @dc exec -T db psql -X -U battery_owner -d fleet_upgrade_copy -At -v ON_ERROR_STOP=1 -c "SELECT name,sha256 FROM public.battery_migration ORDER BY applied_at"
if ($LASTEXITCODE) { throw 'Chưa đọc được lịch sử migration của bản sao.' }
$history
$expected = (Get-FileHash DATABASE/battery/migrations/020_fleet_shared.sql -Algorithm SHA256).Hash.ToLowerInvariant()
$applied = @($history | Where-Object { $_.StartsWith('020_fleet_shared.sql|') })
$env:EV_MIGRATION_DSN = 'postgresql://battery_owner:battery-owner-local@db:5432/fleet_upgrade_copy'
if ($applied.Count -eq 0) {
    docker @dc run --rm --no-deps -T -e EV_MIGRATION_DSN migrate python -m ev_battery db migrate --grant-runtime
    if ($LASTEXITCODE) { throw 'Migration trên bản sao chưa thành công.' }
} elseif ($applied.Count -ne 1 -or $applied[0] -ne "020_fleet_shared.sql|$expected") {
    throw 'Lịch sử 020 khác file trong checkout. Kiểm tra bản sao trước khi tiếp tục.'
}
docker @dc exec -T db psql -U battery_owner -d fleet_upgrade_copy -c "SELECT name,sha256 FROM public.battery_migration ORDER BY name"
~~~

Với TimescaleDB, đặt `EV_DB_IMAGE=timescale/timescaledb:2.20.3-pg16` và `EV_TIMESCALE=true` trước khi tạo stack riêng. Runner tạo schema Fleet bên cạnh hypertable `ev_battery.telemetry`. Kiểm tra bằng `timescaledb_information.hypertables`.

### Thiết lập Google do chủ dự án thực hiện

1. Chọn project Google Cloud, liên kết billing sau khi được đồng ý, bật **Places API (New)** và **Routes API**. Giới hạn key máy chủ theo hai API và IP egress phù hợp. Đặt quota và cảnh báo ngân sách. [Bảo vệ API key](https://developers.google.com/maps/api-security-best-practices)
2. Xác nhận điều khoản theo địa chỉ billing. Đặt `GOOGLE_MAPS_SERVER_API_KEY` trong secret của API và chọn `FLEET_ROUTING_PROVIDER=google`. Places dùng Autocomplete tiếng Việt trong phạm vi Việt Nam, tính phí theo request, lấy ID và nhãn ngắn. Compute Routes dùng `DRIVE`, place ID cho hai đầu và tọa độ điểm sạc cấu hình làm intermediate stop. [Places Autocomplete](https://developers.google.com/maps/documentation/places/web-service/place-autocomplete) · [Compute Routes](https://developers.google.com/maps/documentation/routes/compute_route_directions) · [Điều khoản Google Maps](https://cloud.google.com/maps-platform/terms)
3. `FLEET_GOOGLE_REQUESTS_PER_MINUTE` mặc định 30 lượt upstream mỗi phút mỗi tiến trình, tính cả retry. Timeout connect 1,5 giây và I/O 3 giây mỗi lần. Lỗi tạm thời có tối đa một lần thử lại. UI React gọi FastAPI và hiển thị danh sách có attribution. Nếu bổ sung bản đồ, dùng Google Maps với key browser riêng, giới hạn theo website và API. [Hướng dẫn attribution](https://developers.google.com/maps/documentation/routes/policies)

## Nghiệm thu

| Gate | Trạng thái | Bằng chứng |
| --- | --- | --- |
| ROUTING_MOCK | PASS | Edge tạo nháp, tải lại và xác nhận chuyến qua sạc. Tuyến thẳng, tuyến gần, tuyến xa, đổi địa điểm và trường hợp không có tuyến cho đúng kết quả. Phương án thứ hai bị chặn với `SCHEDULE_CONFLICT` sau khi chuyến thứ nhất chiếm lịch. |
| GOOGLE_LIVE | NOT RUN | Stack chạy mock, key Google để trống. MockTransport kiểm tra hợp đồng Places/Routes, thiếu key, lỗi quyền, timeout, quota và số lần thử lại. |
| SHARED_DB | PASS | Migration 020 có cùng SHA-256 trên PostgreSQL mới, bản sao nâng cấp và TimescaleDB 2.20.3. Kiểm thử xác nhận FK, giới hạn quyền, khoảng lắp theo thời điểm và chống trùng ca theo xe hoặc tài xế. `ev_battery.telemetry` vẫn là hypertable ở môi trường TimescaleDB. |
| BATTERY_REGRESSION | PASS | Edge Admin phát 6/6 mẫu IFD v1 qua Kafka, đối soát đủ 6, lỗi và tồn đọng bằng 0. API nội bộ trả đúng ID dự đoán. Thiếu bearer trả 401 và sai scope trả 403. Trong bài test, outbox ở trạng thái `RETRY` vì tắt receiver. |

**Đối chiếu phân công.** Trong PostgreSQL, nhiệm vụ `34f7a28a-7b21-47bd-ae04-c4e1788db751` có trạng thái `ASSIGNED` và ba điểm dừng theo thứ tự nhận → sạc → giao. Phân công tham chiếu dự đoán `d1a121ea-aebc-42e9-a0b7-c761de13e547`. Dự đoán khớp cả xe `DEMO-EV-001`, pin `DEMO-BAT-001` và thời điểm đo. Mẫu là replay có nhãn `NORMAL`. [Kết quả theo ID](evidence/routing-shared-db.json) · [Ảnh xem tuyến trên Edge](evidence/fleet-preview.png)

**Đối chiếu nâng cấp.** SHA-256 của `020_fleet_shared.sql` là `5518cf8f4383b2b7ecb6a98eaaa33d0f20c1fcc93a4dbf78703c3e11f7671414`. Sau nâng cấp, `fleet_upgrade_copy` giữ đủ 13 dự đoán, 13 dòng telemetry, cùng nội dung từng bảng, bộ 6 ID dự đoán IFD của phiên nghiệm thu cũ và checksum của 3 migration nền. Lượt kiểm tra cuối đọc trực tiếp lịch sử và fingerprint từ DB. [Số liệu trước và sau](evidence/routing-shared-db.json)

**Kết quả chạy.** Pytest thu thập và chạy đạt 27 hàm test, gồm 14 integration, 6 unit pin và 7 Fleet. Tệp JUnit ghi 32 ở trường `tests` vì một hàm Fleet có 5 subtest. Số lỗi, thất bại và bỏ qua đều bằng 0. Build frontend thành công và 10/10 test frontend đạt. Swagger đang chạy có 10 thao tác Fleet trên 9 đường dẫn. Bundle React và log API test đã được rà với các bí mật dùng trong nghiệm thu. HEAD khi kiểm tra là `5e030cc64276b1e84bfa980846a719c6c12c9315`. Phần Fleet thuộc các thay đổi cục bộ trên commit này.

Giao diện ca, chuyến và bảo trì mô phỏng cũ vẫn dùng kịch bản cục bộ. Lát cắt PostgreSQL bao gồm màn tạo và tra nhiệm vụ điều phối cùng API Fleet. Phân công dùng fixture tuyến mock. Nhận cảnh báo vận hành, đặt chỗ sạc, dẫn đường và tối ưu nhiều xe nằm ngoài lát cắt.

- `FRONTEND/src/fleet/`, `DispatchPages.tsx` và logo trong `FRONTEND/public/media/` hiện thực màn điều phối.
- `BACKEND/battery/src/ev_battery/fleet/`, API và CLI hiện thực routing, tính năng lượng, quyền, đọc đánh giá pin, lưu lịch và seed.
- `DATABASE/battery/migrations/020_fleet_shared.sql`, `db.py`, `compose.yaml` và `.env.example` cấu hình schema, quyền và triển khai.
- `BACKEND/battery/tests/test_fleet_routing.py`, `BACKEND/battery/tools/check-fleet-shared-db.py` và `FRONTEND/tests/fleet-routing.e2e.cjs` tái lập kiểm thử.
