# Báo cáo LaTeX

## Định dạng hiện tại

Khổ giấy A4 (21 × 29,7 cm). Lề trái 2 cm; lề trên, dưới và phải 1,5 cm theo thiết lập Google Docs. Đã giảm khoảng trống trên/dưới tiêu đề chương. Danh mục từ viết tắt có bảng trống hai cột theo bản gốc, chưa tự điền thuật ngữ.

Chữ nội dung dùng Arial 15 pt (tăng từ 13 pt); cỡ cơ sở của công thức trong nội dung là 17 pt (tăng từ 13 pt). Chỉ số trên/dưới được thu nhỏ theo quy tắc trình bày toán học. Chữ trong bảng và chú thích dùng 13 pt. Thông số tập trung tại config/preamble.tex.
Đoạn văn thông thường thụt đầu dòng 1 cm, kể cả đoạn đầu sau tiêu đề. Dùng một dòng trống để bắt đầu đoạn mới; không gõ tab hoặc nhiều dấu cách để căn lề. Dòng tiếp diễn qua trang không thụt lại. Tiêu đề, công thức căn giữa, nhãn danh sách, nội dung ô bảng và trang thông tin có cách căn riêng.
Trang thông tin đề tài có tiêu đề TÓM TẮT BÁO CÁO và các đường kẻ chia nhóm theo mẫu Google Docs.

## Cách mở và biên dịch

Mở REPORT.code-workspace bằng VS Code, hoặc mở trực tiếp thư mục REPORT bằng File > Open Folder.
Mở main.tex, bấm Ctrl+Alt+B để biên dịch, Ctrl+Alt+V để xem PDF. Khi lưu tệp .tex, LaTeX Workshop tự biên dịch lại.
Nếu mở cả dự án EV-FLEET-MANAGEMENT, hãy dùng cấu hình .vscode ở gốc dự án được cung cấp cùng môi trường này.

PDF kết quả: build/main.pdf. Thư mục build chứa tệp sinh tự động; không sửa nội dung báo cáo tại đây.
Biên dịch từ terminal trong REPORT: latexmk main.tex.
MiKTeX có thể tải thêm gói còn thiếu trong lần biên dịch đầu.

## Tệp cần sửa

- main.tex: ghép các phần, tạo mục lục và danh mục tự động.
- config/preamble.tex: font, lề trang, công thức và kiểu trình bày.
- frontmatter/thong-tin.tex: mẫu thông tin đề tài dùng trong bản công khai. Nếu cần điền thông tin cá nhân, sao chép mẫu thành `frontmatter/thong-tin.local.tex` và chỉnh tệp này. Khi có bản cục bộ, LaTeX sẽ dùng bản đó và Git sẽ bỏ qua tệp.
- frontmatter/tom-tat.tex: Tóm tắt và Abstract.
- frontmatter/tu-viet-tat.tex: danh mục từ viết tắt còn trống trong bản nguồn.
- chapters/chuong-01-gioi-thieu.tex: toàn bộ Chương 1.
- chapters/chuong-02-kien-thuc-nen-tang.tex: Chương 2 đến hết 2.4.3. Viết tiếp 2.4.4 ở cuối tệp này.
- references/tai-lieu-tham-khao.tex: 14 nguồn đã có, giữ nguyên thứ tự. Trích dẫn trong nội dung dùng khóa ref1 ... ref14.
- figures/: đặt hình ảnh của báo cáo.
- source/toi-2.4.3-original.md: bản nguồn sao lưu cục bộ, được Git bỏ qua.

## Quy ước chuyển đổi

Nội dung được lấy từ bản tới 2.4.3.md, không tự viết các mục chưa hoàn thành.
Mục lục, danh mục bảng, số chương/mục và số trang được LaTeX tạo tự động; không gõ lại số trong tiêu đề.
Công thức được chuyển sang cú pháp LaTeX biên dịch được, nhãn tiếng Việt trong công thức dùng text. Công thức SoH được viết dưới dạng phân số tương đương.
Bảng 2.1–2.3 được chuyển sang longtable và tự đánh số. Danh mục từ viết tắt còn trống và các thông tin hợp tác còn thiếu được giữ theo bản nguồn.
Tài liệu tham khảo giữ nội dung bản nguồn; các nguồn đang thiếu thông tin thư mục vẫn cần chuẩn hóa khi hoàn thiện báo cáo.
Đây là cấu hình làm việc để viết tiếp, không xác nhận thay thế toàn bộ quy định định dạng của khoa.

Để thêm Chương 3: tạo chapters/chuong-03-cong-trinh-lien-quan.tex với lệnh chapter ở đầu, rồi thêm include tương ứng trong main.tex trước tài liệu tham khảo.
Không xóa build khi LaTeX đang biên dịch. Các dữ liệu lớn, khóa bí mật của phần mềm không lưu trong REPORT.
