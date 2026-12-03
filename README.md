# EV Fleet Management

Dự án đồ án chuyên ngành HCMUT HK261: Hệ thống quản lý đội xe điện thời gian thực hỗ trợ bởi trí tuệ nhân tạo.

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
