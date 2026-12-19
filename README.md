# EV Fleet Management

Dự án đồ án chuyên ngành HCMUT HK261: Hệ thống quản lý đội xe điện thời gian thực hỗ trợ bởi trí tuệ nhân tạo.

## Chạy bản tích hợp

Từ gốc repo, dùng Docker Desktop kiểu Linux và PowerShell 7. Stack phục vụ React và FastAPI cùng origin. Chọn profile `mock` để nhận biên nhận cảnh báo trong môi trường demo.

```powershell
Copy-Item .env.example .env
docker compose build api
docker compose --profile mock up -d --wait --no-build
$env:EV_ADMIN_PASSWORD = Read-Host 'Mật khẩu quản trị pin demo, tối thiểu 12 ký tự' -MaskInput
docker compose exec -e EV_ADMIN_PASSWORD api python -m ev_battery db bootstrap-admin --username fleet-admin
docker compose exec api python -m ev_battery db seed-demo --username fleet-admin --vehicles 3
```

Mở [giao diện tích hợp](http://localhost:58400) và vào **Phân tích pin**. Dùng tài khoản vừa tạo cho phần pin. Bộ chọn vai trò đội xe ở thanh trên chạy theo kịch bản mô phỏng của FE. Có thể mở [Swagger](http://localhost:58400/docs) để xem hợp đồng dịch vụ.

Để thử cảnh báo, dùng nguồn **Fixture kiểm thử CELL** và tệp `BACKEND/battery/tests/fixtures/demo_cell.csv`. Sau khi báo cáo chất lượng đạt, công bố, chọn một cặp xe/pin demo, phát với tốc độ 1000 và xem kết quả. Trong mục **Cảnh báo**, bật **Gồm dữ liệu phát lại** để thấy biên nhận của bộ nhận MOCK.

### Điều phối đội xe

Manager dùng màn **Điều phối chuyến** để xem tuyến, kiểm tra điều kiện và lưu nhiệm vụ trong cùng PostgreSQL với phân hệ pin. [Hướng dẫn seed demo, nối đánh giá pin và thiết lập Google](REPORT/fleet/ROUTING_SHARED_DB.md)

### Đăng ký IFD đã huấn luyện

Bundle của lượt thí nghiệm được giữ cục bộ trong `AI/battery/artifacts/ifd-cell-v1`, gồm model, manifest, split và chỉ số. Checkout sạch có thể tái tạo bundle theo tài liệu kiến trúc. Để đăng ký bundle hiện có vào volume Compose, chạy các lệnh sau.

```powershell
$apiId = docker compose ps -q api
docker cp AI/battery/artifacts/ifd-cell-v1 "${apiId}:/tmp/ifd-cell-v1"
docker compose exec api python -m ev_battery ml register --username fleet-admin --bundle /tmp/ifd-cell-v1 --version proxy-v1
```

Tệp normal cục bộ ở `DATA/battery/incoming/task_1_2_normal.csv`. Dùng nguồn **PyBaMM SPMe CELL normal**, công bố và bật **Chọn mô hình và chính sách**, rồi chọn **ifd-cell · proxy-v1**. Bộ mặc định của fixture dùng để trình diễn chu trình cảnh báo xác định.

### Phát triển và kiểm thử

```powershell
python -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r BACKEND/battery/requirements.lock
& $py -m pip install --no-deps --no-build-isolation -e .
& $py -m pytest BACKEND/battery/tests/unit
& .\BACKEND\battery\tools\test-integration.ps1
```

Lệnh integration cần các service DB và Kafka trong Compose và tự tạo database/topic thử nghiệm riêng. TimescaleDB dùng database sạch, cổng và project name riêng cùng image `timescale/timescaledb:2.20.3-pg16` và `EV_TIMESCALE=true`. Dữ liệu thô, volume vận hành, tệp môi trường và model artifact lớn được giữ cục bộ.

[Kiến trúc database, warehouse, ML và API](REPORT/battery/ARCHITECTURE.md) · [Model card](AI/battery/README.md) · [Hướng dẫn FE](FRONTEND/README.md) · [Nghiệm thu IFD v1 trước LSTM](REPORT/battery/PRE_LSTM_HANDOFF.md)

## Cấu trúc thư mục

- BACKEND: API, xác thực và phân quyền, nghiệp vụ đội xe, tiếp nhận dữ liệu và tích hợp kết quả phân tích.
- FRONTEND: Giao diện người dùng, bản đồ và bảng điều khiển giám sát.
- DATABASE: Lược đồ dữ liệu, migration, dữ liệu khởi tạo và truy vấn SQL. Không lưu trực tiếp các tệp vận hành của máy chủ cơ sở dữ liệu ở đây.
- REPORT: Mã nguồn báo cáo LaTeX, các chương, hình ảnh và tài liệu tham khảo.
- AI: Tiền xử lý dữ liệu cho mô hình, huấn luyện, đánh giá, cấu hình và thành phần suy luận của mô hình.
- SIMULATOR: Bộ phát lại dữ liệu và kịch bản giả lập xe, pin, GPS, hành trình và điểm dừng sạc.

## Quy ước ban đầu

- Nghiệp vụ quản lý đội xe nằm trong BACKEND; mô hình và quy trình học máy nằm trong AI.
- SIMULATOR tạo hoặc phát lại dữ liệu phục vụ phát triển và kiểm thử; dữ liệu cần có thông tin nguồn gốc.
- Điểm sạc là các điểm giả lập có vị trí và công suất hiệu dụng cố định, được giả định luôn có chỗ phục vụ. Không mở rộng sang quản lý trạm sạc.
- Các tệp dữ liệu lớn, trọng số mô hình và thông tin bí mật không đưa trực tiếp vào Git.
- Các lựa chọn framework và cấu trúc bên trong mỗi thành phần sẽ được xác định khi bắt đầu triển khai.
