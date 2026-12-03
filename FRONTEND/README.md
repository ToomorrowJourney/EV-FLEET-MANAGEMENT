# EV-Battery Fleet Manager

Frontend React cho đồ án quản lý đội xe điện của HCMUT. Ứng dụng chạy cục bộ và dùng kịch bản Fleet & Route Replay minh họa. Bốn vai trò dùng chung dữ liệu demo trong cùng trình duyệt.

## Chạy trên Windows

Yêu cầu Node.js 22.18 trở lên trong nhánh 22, hoặc Node.js 24 trở lên.

```powershell
Set-Location 'D:\Projects\EV-FLEET-MANAGEMENT\FRONTEND'
npm.cmd ci
npm.cmd run dev
```

Mở địa chỉ Local do Vite in ra, thường là `http://127.0.0.1:5173/`. Bản demo mở ở vai trò quản lý. Bấm tên tài khoản ở góc phải để đổi vai trò hoặc về màn hình chọn tài khoản demo. Các tài khoản dưới đây là dữ liệu minh họa và dùng trực tiếp trong trình chọn.

| Vai trò | Tài khoản gợi ý | Tác vụ đầu tiên |
|---|---|---|
| Quản lý đội xe | Nguyễn Minh Anh (`manager`) | Mở Điều phối chuyến hoặc Tổng quan |
| Tài xế | Trần Đức Huy (`driver-01`), Lê Thị Ngọc (`driver-02`) | Mở chuyến được giao hoặc phiếu cần bàn giao |
| Kỹ thuật viên | Phan Quốc Bảo (`tech-01`) | Mở phiếu BT-024 |
| Quản trị viên | Nguyễn Gia Linh (`admin`) | Xem hồ sơ người dùng và chỉnh quyền trong demo |

## Chạy các luồng chính

1. **Điều phối.** Mở nhiệm vụ **NV-021** và yêu cầu gợi ý. EV-01 có phương án đi thẳng. EV-02 có phương án dừng ở điểm sạc An Phú. Xem từng mốc năng lượng, xác nhận và đổi đúng tài khoản tài xế được giao để nhận xe. Đổi về quản lý để xem trạng thái cập nhật. Có thể mở Tổng quan ở tab khác với vai trò quản lý để thay đổi độ mới dữ liệu trước khi xác nhận phương án.
2. **Viễn trắc.** Trong Tổng quan, mở **Phát lại dữ liệu demo**, chọn xe và thử bản tin trùng, đến muộn hoặc sai. Dùng **Tăng 5 phút, xe chọn ngừng gửi** để quan sát dữ liệu cũ. Mô phỏng gián đoạn, tiến đồng hồ rồi khôi phục để kiểm tra bản tin chờ. Xem số đo theo bộ pin và ngày trong Lịch sử viễn trắc.
3. **Bảo trì.** Mở phiếu **BT-024** đã giao cho kỹ thuật viên Phan Quốc Bảo. Trần Đức Huy xác nhận bàn giao. Phan Quốc Bảo tiếp nhận, ghi kết quả và đề nghị trả, có thể thử tháo pin và lắp bộ tương thích. Trần Đức Huy xác nhận nhận lại. Quản lý duyệt đóng và xét đưa xe về sẵn sàng. Phiếu **BT-023** có hạn chế khai thác để thử việc đóng phiếu mà xe vẫn chưa được phép nhận chuyến mới.
4. **Kiểm soát quyền và báo cáo.** Quản trị viên đổi hoặc thu hồi quyền của một tài khoản demo. Sau khi lưu, các thao tác tiếp theo áp dụng quyền mới. Quản lý chọn thời gian trong Báo cáo vận hành, rồi mở bản ghi nguồn để đối chiếu số tổng hợp.

Chọn **Khôi phục dữ liệu mẫu** trong menu tài khoản quản lý để chạy lại từ đầu. Dữ liệu demo lưu bằng `localStorage` theo địa chỉ chạy ứng dụng. Tài khoản đang dùng lưu riêng theo tab. Các mốc của kịch bản dùng giờ Việt Nam và bắt đầu lúc 08:30 ngày 19/11/2026.

## Cấu trúc và cấu hình

- `src/App.tsx` cung cấp phiên demo, điều hướng, nguồn dữ liệu dùng chung và xử lý kết quả các thao tác.
- `src/domain.ts` chứa kiểu dữ liệu, dữ liệu mẫu, quy tắc nghiệp vụ, truy vấn theo phạm vi quyền, hành động và phát lại. Tham số dự trữ, ngưỡng độ mới, thời gian chuyển tiếp và giới hạn nạp trong kịch bản nằm ở cấu hình demo.
- `src/Overview.tsx`, `src/DispatchPages.tsx` và `src/OperationsPages.tsx` chứa các màn hình. Giao diện dùng kết quả truy vấn và lệnh định kiểu từ lớp dịch vụ.
- `public/logo-light.png` là biến thể nguồn `1.png` cho nền sáng. `public/logo-dark.png` là biến thể nguồn `2.png` cho thanh điều hướng nền tối. Hai ảnh được thu gọn phần đệm trong suốt và kích thước để tải nhanh. Favicon lấy biểu tượng tia sét từ logo.

Các điểm sạc và nền sơ đồ là dữ liệu minh họa. Năng lượng tuyến dùng suất tiêu hao tham chiếu và dữ liệu mẫu. Cảnh báo phát lại dùng quy tắc minh họa. Ngưỡng demo phục vụ kiểm tra hành vi giao diện.

**Tích hợp API.** Phiên bản này dùng dịch vụ demo tại máy và chưa có biến môi trường API vì dự án chưa cung cấp hợp đồng. Khi tích hợp, điểm thay thế là luồng truy vấn và thực thi lệnh trong `App.tsx` cùng các kiểu trong `domain.ts`. Cần đồng bộ thao tác xác thực và thu hồi quyền, phạm vi từng tài nguyên, lỗi xung đột và trường viễn trắc gồm mã sự kiện, thời điểm sự kiện, tiếp nhận và kết quả sẵn sàng. Máy chủ có trách nhiệm quyết định quyền và kiểm tra lại điều kiện ghi trong giao dịch. Bộ chọn vai trò và khôi phục dữ liệu mẫu là công cụ của demo.

## Kiểm tra

```powershell
npm.cmd run typecheck
npm.cmd run lint
npm.cmd test
npm.cmd run build
```

`npm.cmd test` kiểm tra trực tiếp dịch vụ demo. `npm.cmd run preview` chạy bản build cục bộ. Các phép đo p50/p95/p99, tải tham chiếu, độ trễ thuật toán và kiểm tra phục hồi hệ thống tích hợp cần thực hiện trên backend, simulator và hạ tầng thật.

## Đối chiếu yêu cầu

Tài liệu đối chiếu là bản `done 4.3.2.md`. Các mã US theo mục 4.3.1.1. Các yêu cầu chức năng dưới đây có điểm kiểm tra trong Frontend hoặc dịch vụ demo. FR-20 được hiện thực dù mức ưu tiên trong báo cáo là *Nên có*.

| Yêu cầu | User Story | Màn hình và hành vi kiểm tra |
|---|---|---|
| FR-01 | US-01 | Phương tiện và Bộ pin. Lưu hồ sơ có mã duy nhất, xem pin hiện hành và lịch sử liên kết. |
| FR-02 | US-02 | Nhiệm vụ vận tải. Lưu điểm nhận/giao, khung giờ và đặc trưng tuyến trước chuyến. |
| FR-03 | US-02 | Ca làm việc. Lập hoặc sửa ca và kiểm tra xung đột xe, tài xế, thời gian chuyển tiếp. |
| FR-04 | US-08, US-09 | Chuyến đi. Tài xế xem ca và chuyển tiến độ, quản lý xem cập nhật. |
| FR-05 | US-03 | Điều phối chuyến. Hiển thị năng lượng dự báo và khả dụng theo kWh, xác định dữ liệu còn thiếu. |
| FR-06 | US-03 | Chi tiết phương án. Kiểm tra dự trữ lúc đến sạc, năng lượng nạp, thời gian và chặng sau. |
| FR-07 | US-03 | Điều phối chuyến. Xem phương án khả thi, phương án bị loại và lý do. |
| FR-08 | US-03 | Xác nhận phân công. Kiểm tra lại ngay trước khi ghi và chuyển chuyến cho tài xế. |
| FR-09 | BR-11 | Phát lại dữ liệu demo. Tiếp nhận, lưu kết quả, nhận diện bản tin trùng/sai/đến muộn. |
| FR-10 | US-04 | Tổng quan và Lịch sử viễn trắc. Hai trục pin, chất lượng dữ liệu và lịch sử sự kiện. |
| FR-11 | US-04, US-08, US-12 | Tổng quan, Chuyến đi và Lịch sử viễn trắc. Vị trí, SoC, thời điểm và phạm vi truy vấn. |
| FR-12 | US-04, US-10 | Cảnh báo pin. Tra căn cứ, đọc riêng theo người nhận và lưu hướng xử lý. |
| FR-13 | US-04, US-10 | Phản ánh sự cố. Tài xế gửi phản ánh có ngữ cảnh, quản lý ghi xử lý. |
| FR-14 | US-05 | Bảo trì. Mở và giao phiếu, xem phiếu đã mở cùng nguồn, chặn chuyến mới. |
| FR-15 | US-11, US-13, US-14 | Chi tiết phiếu. Bàn giao, tiếp nhận và nhận lại theo trình tự. |
| FR-16 | US-12–US-14 | Chi tiết phiếu kỹ thuật. Kết quả kiểm tra, tháo/lắp đúng liên kết và đề nghị trả. |
| FR-17 | US-06 | Chi tiết phiếu quản lý. Đóng phiếu và xét cho xe trở lại khai thác theo điều kiện riêng. |
| FR-18 | US-15 | Tài khoản và quyền. Lưu hồ sơ và báo tên đăng nhập trùng. |
| FR-19 | US-16 | Tài khoản và quyền. Cập nhật vai trò, thu hồi quyền, áp dụng cho yêu cầu tiếp theo. |
| FR-20 | US-07 | Báo cáo vận hành. Lọc ngày, mở dữ liệu nguồn, phân biệt đo được và ước lượng. |

| Yêu cầu | Kiểm tra trong bản demo | Phần cần xác nhận trên hệ thống tích hợp |
|---|---|---|
| NFR-01 | Lịch sử hiển thị từng thời điểm để đối chiếu theo mã sự kiện. | Đo thời gian tiếp nhận đến khi kết quả sẵn sàng, số mẫu, p50/p95/p99 và môi trường tải. |
| NFR-02 | Đồng hồ kịch bản tiến khi xe ngừng gửi, dữ liệu chuyển sang cũ, bản tin muộn giữ nguyên mẫu hiện tại. | Đo từ khi vượt ngưỡng tới lúc giao diện xuất hiện cờ ở ngưỡng đã chốt. |
| NFR-03 | Phát lại qua gián đoạn và khôi phục, đối chiếu mã hợp lệ và bản ghi logic. | Kiểm tra lưu bền và đối chiếu 0 mã hợp lệ bị thiếu, 0 bản ghi logic trùng. |
| NFR-04 | Kiểm tra thao tác ngoài phạm vi chuyến, phiếu, quản trị và sau thu hồi quyền trong dịch vụ demo. | Kiểm tra máy chủ trên từng endpoint và dữ liệu trả về khi đổi quyền. |
| NFR-05 | Truy từ cảnh báo, phiếu, phân công, bàn giao, liên kết pin và báo cáo tới dữ liệu nguồn. | Đối chiếu chứng cứ và lưu lịch sử trên dữ liệu hệ thống. |
| NFR-06 | Thử các lệnh tranh cùng lịch, mở trùng nguồn hoặc lắp cùng pin và kiểm tra trạng thái đầu ra. | Gửi yêu cầu đồng thời thật và kiểm tra giao dịch, tính duy nhất. |
| NFR-07 | Có trạng thái chờ và thời gian phản hồi demo. | Đo phản hồi toàn trình và thời gian tính toán riêng theo kịch bản và ngưỡng đã chốt. |
