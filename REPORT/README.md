# Báo cáo Đồ án Chuyên ngành (LaTeX) — EV-Battery Fleet Manager (EV-BFM)

- **Mã đề tài:** `HK261-DAGD1-254` (Học kỳ 261 — Khoa Khoa học & Kỹ thuật Máy tính, Trường Đại học Bách khoa – ĐHQG TP.HCM)
- **Tên đề tài:** *Xây dựng Hệ thống Quản lý Đội xe Điện Thời gian thực Hỗ trợ bởi AI*
- **Sinh viên thực hiện:** Bùi Quế Lâm (2311813), Lê Vũ Minh Hiếu (2310953)
- **Cán bộ hướng dẫn:** PGS. TS. Võ Thị Ngọc Châu — **Hội đồng:** Hội đồng 14L Đồ án chuyên ngành

## Cấu trúc thư mục `REPORT/`

```text
REPORT/
├── main.tex                  # Tệp gốc ghép toàn bộ báo cáo
├── Package.tex               # Khai báo gói, font Times tiếng Việt, lề trang A4 & header/footer
├── Cover.tex                 # Trang bìa chính thức theo mẫu Khoa KH&KTMT
├── main.pdf                  # Bản biên dịch hoàn chỉnh (181 trang; 148 trang nội dung chính <= 150)
├── frontmatter/              # Lời cam đoan, Lời cảm ơn, Tóm tắt / Abstract, Danh mục từ viết tắt
├── chapters/                 # Chương 1–8, Kế hoạch ĐATN, Tài liệu tham khảo, Phụ lục A–D
├── Images/                   # Toàn bộ sơ đồ UML/EER/ERD, biểu đồ thực nghiệm & ảnh chụp UI/API thật
├── battery/                  # Chứng cứ đo kiểm, benchmark JSON, OpenAPI contract & đối sánh LSTM
└── fleet/                    # Chứng cứ kiểm thử định tuyến trên CSDL dùng chung (routing-shared-db)
```

## Định dạng & quy ước trình bày

- **Khổ giấy & lề:** A4, lề trái `3,0 cm`, lề phải/trên/dưới `2,0 cm`, bật `includehead`/`includefoot` kèm header Trường ĐHBK từ Chương 1 trở đi.
- **Phông chữ:** Họ Times tiếng Việt (UTF-8 / T5), bảng biểu dùng `booktabs` không kẻ đường dọc, đường dẫn/URL ngắt dòng tự động qua `xurl`.
- **Tổng số trang:** `148` trang nội dung chính (Chương 1 đến hết Tài liệu tham khảo, đạt giới hạn $\le 150$ trang) + `16` trang Phụ lục A--D (`181` trang PDF tổng).

## Hướng dẫn biên dịch cục bộ

Cần cài đặt bản phân phối LaTeX (MiKTeX hoặc TeX Live) có gói tiếng Việt (`vntex`/`babel-vietnamese`), `booktabs`, `longtable`, `rotating`, `placeins`, `xurl`, `hyperref`.

Chạy tại thư mục `REPORT/` (biên dịch 2--3 lượt để đồng bộ hoàn toàn Mục lục, Danh mục hình/bảng và tham chiếu chéo):

```powershell
cd REPORT
pdflatex -interaction=nonstopmode main.tex
pdflatex -interaction=nonstopmode main.tex
```

Hoặc dùng `latexmk`:

```powershell
cd REPORT
latexmk -pdf -interaction=nonstopmode main.tex
```

Các tệp trung gian sinh khi biên dịch (`*.aux`, `*.log`, `*.toc`, `*.lof`, `*.lot`, `*.out`, `*.synctex.gz`, `build/`) đã được cấu hình bỏ qua trong `REPORT/.gitignore`.
