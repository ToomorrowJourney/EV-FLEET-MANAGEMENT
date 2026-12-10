# Hợp đồng API v1

Cookie QTV chỉ dùng trên origin cấu hình. Mọi thao tác QTV đổi trạng thái gửi `Origin` và `X-CSRF-Token` do login hoặc `GET /auth/me` cấp. Hai endpoint tạo job nhận `Idempotency-Key` theo tài khoản và thao tác. Lỗi JSON có `code`, `message` và `request_id`.

## Nhập và phát lại

`POST /api/v1/datasets/import` nhận multipart có `file`, `source_id`, `dataset_name`, `version_tag` và `sheet` nếu cần. Response 202 dùng các ID ổn định.

```json
{
  "job_id": "8f17f6c9-49b9-4456-abb8-c102294e4f18",
  "dataset_version_id": "a1a0ed67-70c0-4df2-8aea-e200736d900b",
  "status": "PENDING",
  "status_url": "/api/v1/jobs/8f17f6c9-49b9-4456-abb8-c102294e4f18"
}
```

`POST /api/v1/replay-runs` yêu cầu một mapping cho từng cặp xe/pin trong phiên. `series_id` lấy từ keys trong `quality-report.details.series`. Khi `use_default=true`, backend dùng binding hiện tại, lưu snapshot của hai phiên bản và trả 202.

```json
{
  "dataset_version_id": "a1a0ed67-70c0-4df2-8aea-e200736d900b",
  "use_default": true,
  "speed": 1000,
  "max_rows": 50,
  "mappings": [
    {"series_id": "[\"EV-001\",\"city_drive\",\"42\"]", "vehicle_id": "DEMO-EV-001", "battery_id": "DEMO-BAT-001"}
  ]
}
```

## Đọc đánh giá cho đội xe

`GET /api/v1/internal/battery-assessments?vehicle_id=DEMO-EV-001&include_replay=true&limit=100` nhận Bearer token của service có quyền đối với xe và pin. `from` và `to` có UTC offset, cửa sổ nửa mở tối đa 31 ngày, mặc định 24 giờ trước `as_of`. Cursor xếp theo `event_time DESC, prediction_id DESC`. Trạng thái tổng thể chọn theo toàn bộ phạm vi lọc, kể cả các trang đã đọc.

```json
{"items":[],"next_cursor":null,"data_status":"MISSING","as_of":"2026-12-03T02:01:00Z"}
```

## Nhận cảnh báo ở đội xe

Worker gọi `POST /api/v1/fleet/battery-events`, gửi Bearer token và header `Idempotency-Key` bằng `delivery_id`. Request chuẩn lưu trong `delivery_outbox.payload`, gồm `schema_version`, ID delivery/alert/prediction/run, xe/pin/profile, `predicted_label`, `severity`, thời điểm đo/đánh giá/mở đợt, nguồn/cờ replay, phiên bản model/policy và `evidence`. Bộ giả lập chấp nhận replay trong profile demo/test.

```json
{
  "delivery_id": "3b0e9185-a383-4343-a534-45539bcbd37b",
  "receipt_reference": "mock-3b0e9185-a383-4343-a534-45539bcbd37b",
  "status": "ACCEPTED"
}
```

Lần đầu trả 201. Cùng payload trả 200 với receipt đã lưu. Cùng ID có nội dung khác trả 409. Bên gửi retry với lỗi mạng, 408, 429, 5xx và biên nhận chưa xác minh được. Cùng `delivery_id` được giữ qua mọi lần thử. Backoff tăng dần và áp dụng `Retry-After` dạng số giây trong giới hạn cấu hình. Lỗi cố định đi vào `REJECTED`; hết lần thử đi vào `DEAD_LETTER`.

