# IFD cho hồ sơ pin CELL

Mã huấn luyện và adapter nằm trong `src/ev_battery_ml`. Worker FastAPI dùng cùng adapter với bước đánh giá offline. `evaluation/` lưu manifest, ma trận nhầm lẫn và chỉ số của lượt thí nghiệm. `artifacts/` là vùng cục bộ để lưu bundle và split Parquet.

## Nhãn và tách tập

- Đặc trưng theo thứ tự `voltage_v` (V), `temperature_c` (°C). Nguồn PyBaMM SPMe dùng Prada2013 và lấy tham số còn thiếu từ Chen2020. Điện áp pack 16S1P là giá trị suy ra.
- Nhãn `NORMAL` dựa trên baseline đủ dữ liệu, không kích hoạt sự cố và nằm trong miền cài đặt. Nhãn `ANOMALOUS` giới hạn ở phần trong cửa sổ kích hoạt của proxy sụt áp điện trở, suy giảm làm mát, trôi cảm biến điện áp và trôi cảm biến nhiệt. Bỏ 10% mẫu ở mỗi đầu cửa sổ.
- Cơ sở nhãn ghi trong manifest. Dữ liệu thiếu cảm biến dùng để kiểm thử chất lượng. Aging, current surge và mẫu sau giai đoạn tác động giữ ngoài câu hỏi phân lớp của lượt này.
- 10 xe ảo và 30 họ đường mô phỏng chia theo xe với seed 42. Lượt train dùng 6 xe, validation 2 xe, test 2 xe. Biến thể từ cùng baseline giữ chung `trace_family_id`. Bước kiểm tra tìm waveform nền trùng nhau giữa các nhóm và xác minh SHA tệp nguồn.

| Tập | Số mẫu đủ điều kiện | Số dùng fit |
|---|---:|---:|
| Train | 261.966 | 19.800 |
| Validation | 87.205 | 0 |
| Test | 87.328 | 0 |

## Mô hình và kết quả

SVM RBF dùng chuẩn hóa trong Pipeline, `C=10` và `gamma=0,01`. Decision Tree có độ sâu tối đa 10 và `min_samples_split=5`. Random Forest có 150 cây, độ sâu tối đa 12 và `min_samples_leaf=2`. Hard voting lấy đa số ba phiếu. K-means 3 cụm được fit trên train để phân tích cấu trúc dữ liệu. Các thông số chốt trước khi đánh giá holdout.

| Mô hình | TN | FP | FN | TP | Precision bất thường | Recall bất thường | F1 bất thường |
|---|---:|---:|---:|---:|---:|---:|---:|
| SVM RBF | 53.886 | 1.350 | 0 | 32.092 | 0,9596 | 1,0000 | 0,9794 |
| Decision Tree | 55.236 | 0 | 0 | 32.092 | 1,0000 | 1,0000 | 1,0000 |
| Random Forest | 55.236 | 0 | 0 | 32.092 | 1,0000 | 1,0000 | 1,0000 |
| Hard voting | 55.236 | 0 | 0 | 32.092 | 1,0000 | 1,0000 | 1,0000 |

Các proxy tạo thay đổi trên chính các đại lượng IFD quan sát, nên lớp có thể tách rất rõ trong dữ liệu mô phỏng. Khả năng tổng quát cho pin thật và bài toán PACK cần tập đo độc lập có căn cứ nhãn cấp mẫu. Adapter kiểm tra profile, thứ tự và đơn vị đặc trưng, ánh xạ nhãn, phiên bản thư viện và checksum. Lỗi suy luận có mã `IFD_INFERENCE_ERROR` và nhãn rỗng.

[Manifest huấn luyện](evaluation/training_manifest.json) · [Chỉ số](evaluation/metrics.json) · [Hình ma trận](evaluation/ifd-confusion-matrices.png) · [Hướng dẫn tái lập](../../REPORT/battery/ARCHITECTURE.md)

