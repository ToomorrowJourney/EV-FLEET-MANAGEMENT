# So sánh LSTM offline với IFD v1 · 19/12/2026

**IFD v1 có kết quả cao hơn trong thí nghiệm này.** Trên cùng **87.142 điểm**, F1 của lớp bất thường là **1,000000** với hard voting và **0,996655** với LSTM. Cả hai phát hiện 24/24 đợt mô phỏng. IFD có trung vị độ trễ 0,219 giây và LSTM có trung vị 3,080 giây theo trục thời gian mô phỏng. LSTM được bàn giao ở phạm vi nghiên cứu offline.

## Dữ liệu, cửa sổ và lựa chọn trên validation

Dữ liệu là trace cấp CELL của lần sinh PyBaMM SPMe gốc với seed `24042`. Mỗi trace được xác định theo xe, kịch bản, seed và biến thể lỗi. Khóa điểm v1 được đối chiếu bằng file nguồn, số dòng vật lý và `source_sample_id` sinh từ SHA-256 file cộng số dòng. Chương trình dùng các dòng liên tiếp từ hai Parquet gốc `task_1_2_normal.parquet` và `task_1_4_faults.parquet`. Cửa sổ dùng điện áp V và nhiệt độ °C từ quá khứ tới mẫu đích, gồm chính mẫu đích. Cửa sổ bắt đầu lại khi đổi trace, thiếu đặc trưng, đứt số dòng, thời gian lùi/trùng hoặc bước thời gian vượt chu kỳ danh định một giây. Số bước LSTM theo **số mẫu**. Cửa sổ 32 mẫu trên tập chung có độ dài thời gian trung vị **6,130 giây** do nghiệm PyBaMM có bước thích nghi.

| Tập từ manifest v1 | Xe | Vai trò trong thí nghiệm |
|---|---|---|
| Train | `EV-002`, `EV-003`, `EV-004`, `EV-005`, `EV-009`, `EV-010` | Fit LSTM từ 23.040 điểm đích, gồm 11.520 mỗi lớp. Fit bộ chuẩn hóa trên 244.866 dòng gốc khác nhau thuộc các cửa sổ train. |
| Validation | `EV-001`, `EV-008` | Chọn cửa sổ, số nút ẩn và ngưỡng trên cùng 87.019 điểm đủ 32 mẫu lịch sử. |
| Test | `EV-006`, `EV-007` | Chấm đối chứng sau khi đã lưu cấu hình, bộ chuẩn hóa, ngưỡng và SHA checkpoint. |

Chọn điểm đích train theo trace và lớp bằng seed `42`. Mỗi lần lấy điểm đích, các quan sát trước nó vẫn lấy nguyên từ trace gốc. Bốn cấu hình đều dùng một lớp LSTM một chiều, đầu phân lớp nhị phân, Adam với learning rate 0,003 và 8 epoch. Ngưỡng mỗi ứng viên tối đa hóa F1 lớp bất thường trên validation. Cấu hình cuối dùng **32 mẫu, 32 nút ẩn và ngưỡng `0.4943002164363861`**.

| Cửa sổ (mẫu) | Nút ẩn | Ngưỡng validation | F1 bất thường validation |
|---:|---:|---:|---:|
| 8 | 16 | 0,405166 | 0,994505 |
| 8 | 32 | 0,832171 | 0,994583 |
| 32 | 16 | 0,872505 | 0,980759 |
| 32 | 32 | 0,494300 | 0,996553 |

[Cấu hình thí nghiệm](../../AI/battery/configs/lstm_cell_offline.yaml) · [Đọc trace và căn chỉnh điểm đích](../../AI/battery/src/ev_battery_ml/lstm_data.py) · [Huấn luyện và khóa lựa chọn](../../AI/battery/src/ev_battery_ml/lstm_offline.py)

## So sánh trên đúng cùng điểm test

Trước suy luận, script lưu cohort gồm **87.328** điểm có nhãn hợp lệ theo v1. Giữ **87.142** điểm, gồm **55.050 bình thường** và **32.092 bất thường**. Loại **186 điểm đầu trace** vì thiếu 32 mẫu lịch sử, gồm 93 điểm mỗi xe. Mỗi điểm đủ điều kiện có một dòng dự đoán ghép theo ID gốc. IFD v1 dùng V/T của điểm đích và LSTM dùng 32 quan sát liên tiếp kết thúc tại đó.

| Mô hình | TN | FP | FN | TP | Precision bất thường | Recall bất thường | F1 bất thường |
|---|---:|---:|---:|---:|---:|---:|---:|
| IFD v1 hard voting | 55.050 | 0 | 0 | 32.092 | 1,000000 | 1,000000 | 1,000000 |
| LSTM | 55.050 | 0 | 214 | 31.878 | 1,000000 | 0,993332 | 0,996655 |

Cả 214 mẫu LSTM bỏ sót thuộc proxy trôi cảm biến điện áp, mỗi xe test có 107 mẫu. Ma trận lưu trong JSON có hàng là nhãn thực và cột là nhãn dự đoán, theo thứ tự bình thường rồi bất thường. Chỉ số IFD trên toàn bộ test v1 vẫn được lưu trong [kết quả baseline IFD](../../AI/battery/evaluation/metrics.json).

## Phát hiện theo đợt mô phỏng

Đánh giá theo đợt dùng hai xe test trên các trace đầy đủ, gồm 6 trace bình thường và 24 biến thể lỗi đã dùng ở v1. Cả hai mô hình được chấm trên **275.250 điểm đã đủ lịch sử**. Mốc bắt đầu là mẫu `fault_active=true` đầu tiên, đã đối chiếu với cửa sổ tiêm lỗi trong manifest bộ sinh. Policy `cell-episode · 1` dùng hai nhãn bất thường liên tiếp để mở cảnh báo và hai nhãn bình thường liên tiếp để đóng. Trạng thái được đặt lại ở chỗ đứt chuỗi. Một đợt được tính là phát hiện khi có cảnh báo mở trong cửa sổ lỗi, còn cảnh báo mở ngoài cửa sổ lỗi được tính là cảnh báo giả.

| Mô hình | Đợt phát hiện | Cảnh báo giả | Trung vị trễ (s) | P90 trễ (s) | Trễ lớn nhất (s) |
|---|---:|---:|---:|---:|---:|
| IFD v1 hard voting | 24/24 | 0 | 0,219 | 18,987 | 26,166 |
| LSTM | 24/24 | 0 | 3,080 | 33,032 | 33,875 |

Độ trễ đo từ mốc mô phỏng tới mẫu mở cảnh báo. Phần này gồm cả mẫu chuyển tiếp và phục hồi ngoài danh sách điểm có nhãn v1. [Chính sách cảnh báo](../../BACKEND/battery/configs/policies/demo.yaml)

## Chạy lại và đối chiếu artifact

Dùng PowerShell 7 từ gốc repo với Python 3.12 và môi trường tương thích bundle IFD theo README. Các package PyTorch CPU được cài vào thư mục thí nghiệm cục bộ. Phiên này dùng Python `3.12.10` và PyTorch `2.9.1+cpu`. Nguồn và bundle chỉ được mở khi SHA trùng với bản v1. Ba tệp nguồn cần thiết là manifest bộ sinh và hai Parquet gốc. [Gói PyTorch CPU](https://pytorch.org/get-started/previous-versions/) · [Hướng dẫn tái tạo nguồn và bundle](ARCHITECTURE.md#huấn-luyện-và-phục-vụ-ifd)

```powershell
$py = "../ev_battery_platform/.venv/Scripts/python.exe"
$runtime = ".battery-workspace/lstm-offline-runtime"
# Chạy lệnh cài đặt lần đầu cho thư mục runtime này.
& $py -m pip install --target $runtime --index-url https://download.pytorch.org/whl/cpu -r AI/battery/requirements-lstm-cpu.lock

$env:PYTHONPATH = "$runtime;BACKEND/battery/src;AI/battery/src"
$env:PYTHON_DOTENV_DISABLED = "1"
$env:OMP_NUM_THREADS = "4"
$env:MKL_NUM_THREADS = "4"
$env:OPENBLAS_NUM_THREADS = "1"
$run = "AI/battery/artifacts/lstm-offline-" + (Get-Date -Format "yyyyMMdd-HHmmss")
$offlineArgs = @(
    "--config", "AI/battery/configs/lstm_cell_offline.yaml",
    "--source", "../ev_battery_platform/artifacts/simulation/experiment",
    "--bundle", "AI/battery/artifacts/ifd-cell-v1",
    "--run-dir", $run
)
& $py -m ev_battery_ml.lstm_offline fit @offlineArgs
& $py -m ev_battery_ml.lstm_offline evaluate @offlineArgs
& $py -m pytest AI/battery/tests/test_lstm_offline.py BACKEND/battery/tests/unit -q
git diff --check
```

Kết quả chính trên máy nằm dưới `AI/battery/artifacts/lstm-offline-20261219-v1`. Manifest và dữ liệu dự đoán đủ để đối chiếu từng điểm.

| Tệp dưới thư mục lần chạy | Nội dung |
|---|---|
| `selection.json` | Hash nguồn, baseline, config, code, phiên bản thư viện, nhóm xe, scaler và kết quả chọn trên validation. |
| `lstm_state.pt` | Trọng số đã khóa trước test. |
| `holdout/cohort_manifest.json` và `holdout/test_cohort.parquet` | Cohort ghi trước suy luận, lý do loại, số dòng bắt đầu cửa sổ và khóa mẫu v1. |
| `holdout/test_predictions.parquet` | Nhãn thật, phiếu hard voting, nhãn IFD, xác suất và nhãn LSTM trên từng mẫu chung. |
| `holdout/test_report.json` và `holdout/episodes_by_trace.csv` | Chỉ số theo mẫu và xe, mốc bắt đầu và thời gian phát hiện theo trace. |

Đã chạy lại cả `fit` và `evaluate` trong thư mục riêng với cùng config. Checkpoint, cohort test, dự đoán và CSV theo đợt trùng SHA-256 qua hai lượt. SHA dự đoán là `154c06fbe3f6e7deaf8bbe6dad08a41904e99913b6114fe208ce8694e9b6a5b7`. Kiểm tra độc lập đã so khóa gốc với manifest v1 và tính lại confusion matrix từ Parquet. Suite Python đạt **11/11** ca.
