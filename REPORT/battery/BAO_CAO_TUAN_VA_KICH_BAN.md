# Báo cáo tuần — Phân hệ phân tích pin xe điện

**Ngày 03/12/2026 · EV Fleet Management**

## Kịch bản trình bày khoảng 6 phút

### 0:00–0:45 · Kết quả của tuần

> Thưa thầy/cô, tuần này em đã tích hợp phân hệ phát hiện bất thường pin vào hệ thống quản lý đội xe. Trên web, quản trị viên có thể nhập tệp số đo, kiểm tra chất lượng, cho dữ liệu chạy lại như một luồng đo và xem kết quả của từng mẫu. Kết quả có thể truy ngược tới dòng trong tệp gốc. Em xin minh họa bằng một lượt chạy mô hình đã huấn luyện và một lượt kiểm thử đường đi của cảnh báo.

### 0:45–1:50 · Dữ liệu và huấn luyện

> Đầu vào là điện áp và nhiệt độ ở cấp cell. Em dùng mô hình SPMe trong PyBaMM để sinh các chuỗi vận hành cơ sở. Từ những chuỗi này, em tạo các biến thể có sụt áp, suy giảm làm mát hoặc trôi số đo cảm biến trong một khoảng thời gian được ghi lại. Tệp CSV bình thường được dùng để nhập và phát lại trên web. Lượt huấn luyện đọc hai tệp Parquet chứa chuỗi bình thường và chuỗi có biến thể lỗi.
>
> Em chia 10 xe ảo thành 6 xe huấn luyện, 2 xe kiểm định và 2 xe kiểm thử. Mỗi chuỗi gốc cùng các biến thể của nó nằm trong một tập, để tránh cho mô hình gặp lại cùng một chuỗi dưới dạng khác. Em dùng 19.800 mẫu để khớp mô hình. SVM, cây quyết định và rừng ngẫu nhiên đều đánh giá từng cặp điện áp và nhiệt độ, sau đó hệ thống lấy nhãn được ít nhất hai mô hình chọn.

### 1:50–3:35 · Demo trên web

*Mở **Dữ liệu** → báo cáo chất lượng của `task_1_2_normal`.*

> Bản nhập này có 82.821 dòng hợp lệ thuộc 9 chuỗi. Báo cáo cho em biết dữ liệu đã qua bước kiểm tra và mỗi dòng có thể được truy về tệp gốc.

*Mở **Phiên phát lại** → **Kết quả** ở phiên `355e7b1b` → **Xem mẫu**.*

> Ở đây em phát lại 50 mẫu bình thường từ một chuỗi. Mô hình đã huấn luyện trả 50 nhãn bình thường. Với mỗi mẫu, em xem được điện áp, nhiệt độ, phiếu của từng mô hình và dòng nguồn. Biểu đồ phía trên cho thấy diễn biến số đo trong phiên.

*Đóng chi tiết. Mở **Cảnh báo**, bật **Gồm dữ liệu phát lại**, chọn dòng có biên nhận bắt đầu bằng `mock-fbf` và bấm **Chi tiết chuyển giao**.*

> Để kiểm thử cảnh báo, em chuẩn bị một tệp sáu mẫu có cả điểm bình thường và bất thường. Hai điểm bất thường liên tiếp mở một đợt, hai điểm bình thường liên tiếp kết thúc đợt. Em kiểm tra được bằng chứng của đợt và biên nhận từ bộ nhận mô phỏng phía đội xe.

### 3:35–4:45 · Database, warehouse và API

> PostgreSQL theo dõi cả quá trình vận hành, từ tệp nguồn, lần phát, mẫu đo và nhãn đến cảnh báo và biên nhận. Khi Kafka giao lại một sự kiện, khóa theo phiên và mã sự kiện giúp em xử lý lại mà vẫn giữ một bản ghi logic.
>
> Để làm báo cáo, em xuất dữ liệu của một phiên sang Parquet rồi tổng hợp bằng DuckDB. Em đã đối soát một phiên gồm sáu mẫu đo, sáu kết quả, một đợt cảnh báo và một biên nhận. Số bản ghi khớp qua PostgreSQL, Parquet và DuckDB.
>
> API quy định màn hình gửi gì, backend trả gì và theo dõi tác vụ như thế nào. Chẳng hạn, khi tải CSV, API trả mã tác vụ trước. Giao diện dùng mã đó để theo dõi kiểm tra, rồi cho quản trị viên công bố phiên bản đạt yêu cầu và chọn phiên bản đó để phát lại.

### 4:45–6:00 · Kết quả đánh giá và hướng tiếp theo

> Trên 87.328 mẫu kiểm thử của hai xe ảo giữ riêng, điểm F1 của lớp bất thường là 0,9794 với SVM và 1,0 với cây quyết định, rừng ngẫu nhiên và tổ hợp bỏ phiếu. Các kịch bản lỗi tác động trực tiếp vào điện áp hoặc nhiệt độ, nên hai lớp khá dễ tách trong bộ dữ liệu này. Kết quả cho em một mốc thực nghiệm trên dữ liệu mô phỏng. Khả năng áp dụng với số đo pin thật cần được đánh giá trên một tập độc lập có căn cứ nhãn.
>
> Về hệ thống, bài thử tải riêng chạy 90.000 sự kiện, đối soát đủ và ghi nhận p95 từ lúc gửi đến lúc lưu khoảng 1,44 giây. Bước tiếp theo em muốn xin ý kiến thầy/cô về nguồn dữ liệu độc lập và cách gán nhãn theo mẫu hoặc theo đoạn, để chốt phép đánh giá gần thực tế hơn.

## Thao tác trên web

### Demo từ dữ liệu đã có

1. Mở [Phân tích pin](http://localhost:58400/#/battery). Nếu thấy màn hình đăng nhập, dùng tài khoản quản trị dịch vụ pin đã được cấp. Vai trò **Quản lý** hoặc **Quản trị** ở giao diện đội xe cho phép mở menu.
2. Chọn **Dữ liệu** → hàng `task_1_2_normal` phiên bản `a4ef273eef` → **Báo cáo chất lượng**. Chỉ vào 82.821 dòng hợp lệ, 0 dòng lỗi và 9 chuỗi.
3. Chọn **Phiên phát lại** → **Lịch sử phát lại** → mã `355e7b1b`. Chi tiết phiên cho thấy số dự kiến, số Kafka xác nhận, số đã đối soát và số tồn đọng. Chọn **Xem kết quả của phiên**. Bấm **Xem mẫu** để thấy hai số đo, phiếu của ba mô hình, phiên bản và **Vị trí trong tệp**.
4. Tại lịch sử, nút **Kết quả** của phiên `cc09728a` mở sáu mẫu kiểm thử gồm ba bình thường và ba bất thường. Sau đó chuyển sang **Cảnh báo** và bật **Gồm dữ liệu phát lại**. Bấm **Chi tiết chuyển giao** ở dòng có tiền tố biên nhận `mock-fbf` để xem trạng thái đợt, liên kết bằng chứng và biên nhận. Hai phiên này đã được kiểm tra qua API dịch vụ trước buổi báo cáo.
5. Nếu mở **Kết quả IFD** trực tiếp từ menu và thấy trống, bật **Gồm dữ liệu phát lại** rồi bấm **Áp dụng bộ lọc**. Chọn xe hoặc mở từ một phiên cụ thể để hiện biểu đồ. **Đường ống** dùng để kiểm tra PostgreSQL, Kafka và worker.

[Bằng chứng lượt PyBaMM](evidence/integrated-normal.json) · [Bằng chứng demo trình duyệt](evidence/integrated-browser.json)

### Tự tạo một phiên mới

1. Trong **Dữ liệu**, chọn nguồn **PyBaMM SPMe CELL normal**, chọn [task_1_2_normal.csv](../../DATA/battery/incoming/task_1_2_normal.csv), đặt tên và mã phiên bản, rồi bấm **Nhập tệp**. Sau khi tác vụ hoàn tất, mở **Báo cáo chất lượng** và bấm **Công bố** nếu phiên bản đạt yêu cầu. Có thể chọn luôn bản đã công bố để tiết kiệm thời gian.
2. Trong **Phiên phát lại**, chọn bộ đã công bố, một **Chuỗi nguồn**, `DEMO-EV-001` và `DEMO-BAT-001`. Đặt **Giới hạn mỗi chuỗi** là `50`, **Tốc độ phát** là `20`, rồi tích **Chọn mô hình và chính sách**. Chọn `ifd-cell · proxy-v1` và `cell-episode · 1`, sau đó bấm **Bắt đầu phát**. Mở kết quả khi số đã đối soát đạt số mẫu dự kiến.
3. Để tái hiện cảnh báo, chọn bộ **Fixture tích hợp FE** đã công bố hoặc nhập [demo_cell.csv](../../BACKEND/battery/tests/fixtures/demo_cell.csv) với nguồn **Fixture kiểm thử CELL**. Phát cả sáu mẫu bằng `integration-fixture · 1` và `cell-episode · 1`. Bộ phân loại cố định cho fixture giúp lặp lại kịch bản cảnh báo và biên nhận.

## Văn bản báo cáo

### Cách trình bày theo bài mẫu Tripjoy

Báo cáo Tripjoy giải thích PostgreSQL và nhu cầu migration ở trang 66, diễn giải quan hệ dữ liệu qua nghiệp vụ ở trang 98, trình bày cây API ở trang 111 và ghi môi trường cùng chỉ số kiểm thử ở các trang 127, 131–132. Phần dưới áp dụng cùng cách dẫn dắt. Mỗi mục bắt đầu từ vấn đề của phân hệ pin, giải thích lựa chọn triển khai, rồi chỉ ra kết quả hoặc hiện vật đối chiếu. Số trang theo chân trang của báo cáo. [Báo cáo Tripjoy](../../../tham_khao/HK252_94_DATN_Finish_2210850_2210812_2210794.pdf)

### Bài toán và kiến trúc

Phân hệ phân tích pin hỗ trợ quản trị viên nhận biết mẫu đo bất thường và kiểm tra căn cứ của từng cảnh báo. Đơn vị phân tích là một mẫu đo cấp cell tại một thời điểm. Mô hình IFD (Intelligent Fault Detection) nhận điện áp và nhiệt độ, rồi phân lớp thành `NORMAL` hoặc `ANOMALOUS`. Thiết kế hiện tại giới hạn ở phân lớp nhị phân theo mẫu. Việc chẩn đoán loại lỗi, ước lượng SoH và dự báo tuổi thọ cần dữ liệu và thiết kế đánh giá riêng. [Tài liệu mô hình IFD](../../AI/battery/README.md) · [Nghiên cứu IFD tham khảo của Kamboj và cộng sự](https://pubmed.ncbi.nlm.nih.gov/40890328/)

React cung cấp màn hình quản trị, FastAPI tiếp nhận yêu cầu và tạo công việc nền. Bộ phát đọc dữ liệu đã chuẩn hóa rồi gửi sự kiện vào Kafka theo thời gian của chuỗi nguồn. Consumer đọc sự kiện, gọi bộ phân loại, áp dụng chính sách cảnh báo và ghi PostgreSQL. Dịch vụ chuyển giao lấy thông điệp đã lưu để gửi đến bộ nhận mô phỏng phía đội xe. Dữ liệu vận hành được trích xuất theo phiên sang Parquet để tổng hợp trong DuckDB. Các chức năng điều phối đội xe trên giao diện hiện chạy theo kịch bản mô phỏng. [Kiến trúc trong repo](ARCHITECTURE.md)

### Nguồn dữ liệu và vai trò của các tệp

SPMe là mô hình điện hóa biểu diễn hạt đại diện ở mỗi điện cực và có mô tả điện ly. Bộ sinh dùng PyBaMM với cấu hình nhiệt gộp, lấy Prada2013 làm bộ tham số chính và dùng Chen2020 cho các tham số còn thiếu. Bộ sinh ghi cấu hình và nguồn gốc trong manifest. Trên chuỗi cơ sở, chương trình tạo các biến thể lão hóa và biến thể lỗi bằng cách thay đổi số đo theo kịch bản có kiểm soát. Các biến thể lỗi tạo dấu hiệu để đánh giá thuật toán trong mô phỏng. [Tài liệu PyBaMM SPMe](https://docs.pybamm.org/en/stable/source/examples/notebooks/models/SPMe.html) · [Mã sinh dữ liệu](../../SIMULATOR/battery/generate_all.py) · [Mã tạo biến thể](../../SIMULATOR/battery/src/ev_battery_data/transforms.py)

| Nhóm tệp | Vai trò đã kiểm chứng |
|---|---|
| `DATA/battery/incoming/task_1_2_normal.csv` | CSV PyBaMM bình thường đã nhập lên web để kiểm tra chất lượng và phát lại. Lượt tích hợp đọc 82.821 dòng hợp lệ của 9 chuỗi, rồi chọn 50 mẫu để chạy IFD. |
| `task_1_2_normal.parquet`, `task_1_4_faults.parquet` | Đầu vào huấn luyện ngoại tuyến, thuộc một đợt sinh riêng cho 10 xe ảo. Manifest khóa SHA-256 của hai tệp và cấu hình tạo dữ liệu. Bộ sinh xuất các nhóm normal, aging và faults dưới cả CSV lẫn Parquet. |
| `task_1_3_aging.csv/.parquet` | Dữ liệu mô phỏng lão hóa được sinh riêng. Lượt huấn luyện hai lớp hiện tại dùng nhóm normal và nhóm fault proxy. |
| `BACKEND/battery/tests/fixtures/demo_cell.csv` | Sáu dòng kiểm thử có giá trị định trước, phục vụ kiểm tra chính sách cảnh báo, giao diện, lần gửi và biên nhận. |

CSV trên web có thời gian tương đối `time_s`. Ánh xạ nguồn xác định một chuỗi bởi `vehicle_id`, `drive_scenario` và `seed`. Hai cột `cell_voltage_v` và `cell_temperature_c` được chuẩn hóa thành `voltage_v` (V) và `temperature_c` (°C). Dòng điện và SoC có thể được lưu với số đo để tra cứu khi nguồn cung cấp. Vector đưa vào mô hình chỉ gồm hai đặc trưng V/T. Tệp Parquet của thí nghiệm 10 xe đang nằm ở thư mục dữ liệu của đợt huấn luyện trong `DACN/ev_battery_platform`. Repo tích hợp chứa mã sinh lại, manifest đánh giá, model bundle cục bộ và CSV dùng để demo. [Ánh xạ CSV PyBaMM](../../BACKEND/battery/configs/sources/pybamm_cell.yaml) · [Manifest đợt sinh 10 xe](../../../ev_battery_platform/artifacts/simulation/experiment/dataset_manifest.json) · [Manifest huấn luyện](../../AI/battery/evaluation/training_manifest.json)

Tệp XLSX SoC công khai đã được kiểm kê để xem xét ở bước đánh giá dữ liệu. Tệp có nhiệt độ môi trường và thông tin sạc/xả, đang ở trạng thái `REVIEW_REQUIRED` về profile và căn cứ nhãn lỗi. Kết quả IFD trong báo cáo tuần này đến từ hai tệp Parquet mô phỏng ở bảng trên. [Bảng kiểm kê tệp](evidence/file_inventory.csv)

### Thiết kế và đánh giá mô hình

1. **Gán nhãn theo kịch bản.** Mẫu nền đủ dữ liệu và trong phạm vi cấu hình được gán `NORMAL`. Nhãn `ANOMALOUS` lấy từ phần bên trong cửa sổ tác động của bốn proxy gồm sụt áp do nhánh dòng ký sinh, suy giảm làm mát, trôi cảm biến điện áp và trôi cảm biến nhiệt. Loại biên theo 10% độ dài cửa sổ ở mỗi đầu. Mẫu mất cảm biến phục vụ kiểm thử chất lượng dữ liệu.
2. **Chia theo xe và kiểm tra nguồn.** Chia 10 xe ảo và 30 họ chuỗi thành 6 xe train, 2 validation, 2 test. Chuỗi cơ sở và các biến thể giữ cùng `trace_family_id`. Kiểm tra dấu vân tay của dạng sóng để phát hiện chuỗi nền trùng giữa các nhóm xe. Tập train có 261.966 mẫu đủ điều kiện. Bước lấy mẫu giới hạn 220 mẫu trên mỗi tổ hợp họ chuỗi, nhãn và loại proxy, còn 19.800 mẫu dùng để fit. Tập validation có 87.205 mẫu và tập test có 87.328 mẫu.
3. **Huấn luyện có giám sát.** SVM dùng StandardScaler và kernel RBF với `C=10`, `gamma=0.01`. Decision Tree có độ sâu tối đa 10. Random Forest dùng 150 cây với độ sâu tối đa 12. Hard voting chọn nhãn theo đa số phiếu của ba mô hình. K-means được fit riêng trên train để khảo sát cụm dữ liệu. Các thông số được chốt trước khi đánh giá trên test.
4. **Đóng gói và triển khai.** Worker tải bundle phiên bản `ifd-cell · proxy-v1` đã qua kiểm tra và dùng cùng adapter suy luận với bước đánh giá. Mỗi replay chốt phiên bản dữ liệu, model và chính sách. Lượt huấn luyện lại sau khi chuyển mã vào repo cho cùng SHA của bundle, bảng chỉ số và manifest chia tập.

[Mã huấn luyện](../../AI/battery/src/ev_battery_ml/train.py) · [Cấu hình IFD](../../AI/battery/configs/ifd_cell.yaml) · [Hard voting trong scikit-learn](https://scikit-learn.org/stable/modules/generated/sklearn.ensemble.VotingClassifier.html) · [Đối chiếu lần huấn luyện lại](evidence/ported-training-reproducibility.json)

| Bộ phân loại | F1 lớp bất thường trên test | Mẫu bình thường dự đoán nhầm | Mẫu bất thường bị bỏ sót |
|---|---:|---:|---:|
| SVM RBF | 0,9794 | 1.350 | 0 |
| Decision Tree | 1,0000 | 0 | 0 |
| Random Forest | 1,0000 | 0 | 0 |
| Hard voting | 1,0000 | 0 | 0 |

Test gồm 55.236 mẫu bình thường và 32.092 mẫu bất thường của hai xe giữ riêng. F1 tổng hợp precision và recall của lớp bất thường. Ở lượt test này, hard voting bằng điểm hai mô hình cây. Trên validation, Decision Tree có 264 mẫu bất thường bị bỏ sót, trong khi tổ hợp bỏ phiếu giữ F1 bằng 1,0. Phép đo cho biết khả năng phân biệt bốn kiểu dấu hiệu đã cấu hình. Đánh giá tổng quát hóa cần số đo độc lập, điều kiện vận hành đa dạng và nhãn có căn cứ. [Bảng chỉ số đầy đủ](../../AI/battery/evaluation/metrics.json) · [Ma trận nhầm lẫn](../../AI/battery/evaluation/ifd-confusion-matrices.png)

### Cơ sở dữ liệu nghiệp vụ

PostgreSQL lưu trạng thái mà giao diện và các worker đọc, ghi khi hệ thống chạy. Các bảng xe, pin và hồ sơ đo xác định cặp xe/pin hợp lệ và đặc trưng tương thích. Nhóm `data_source`, `dataset_version` và `quality_report` ghi ánh xạ, checksum và kết quả kiểm tra tệp. `background_job`, `replay_run`, `model_version` và `policy_version` lưu công việc, tiến trình phát và phiên bản đã chọn. `telemetry` lưu số đo, `prediction` lưu nhãn và phiếu, còn `quarantine_record` lưu mẫu lỗi cùng vị trí Kafka. Trình đọc báo cáo có thể lần từ một dự đoán về đúng lần phát, mẫu đo và dòng trong tệp. [Từ điển dữ liệu](../../DATABASE/battery/TU_DIEN_DU_LIEU.md) · [Migration runtime](../../DATABASE/battery/migrations/010_runtime.sql)

Consumer ghi kết quả trong transaction PostgreSQL rồi xác nhận vị trí đã đọc với Kafka. `event_registry` nhận diện một sự kiện theo `(run_id, event_id)`. Khi Kafka giao lại cùng sự kiện với cùng nội dung, hệ thống giữ một bản ghi logic. Cùng mã với nội dung khác được ghi nhận xung đột. Ca thử dừng consumer sau khi ghi DB và trước khi xác nhận Kafka đã quan sát sự kiện được đọc lại, xử lý trùng và đối soát đủ. [Ca thử khởi động lại consumer](evidence/TC-P05.json) · [Tài liệu Kafka Consumer](https://kafka.apache.org/39/javadoc/org/apache/kafka/clients/consumer/KafkaConsumer.html)

Cảnh báo là một đợt có thể liên kết nhiều mẫu bằng `alert_evidence`. Với chính sách demo, hai nhãn bất thường liên tiếp mở đợt và hai nhãn bình thường liên tiếp kết thúc đợt. `delivery_outbox` lưu công việc gửi ngay trong giao dịch tạo cảnh báo. Worker gửi lại khi có lỗi tạm thời với cùng `delivery_id`, còn `delivery_attempt` lưu từng lần thử để đối chiếu với biên nhận. Bản tích hợp đang dùng PostgreSQL. DDL có tùy chọn TimescaleDB cho bảng số đo khi dựng với cấu hình tương thích. [Chính sách demo](../../BACKEND/battery/configs/policies/demo.yaml) · [DDL tùy chọn TimescaleDB](../../DATABASE/battery/baseline/02_enable_timescaledb.sql)

### Kho dữ liệu và đối soát

Kho dữ liệu tổ chức lịch sử theo các lớp. **Bronze** giữ tệp nhập gốc theo SHA-256. **Silver** chứa mẫu hợp lệ dưới dạng Parquet với đơn vị thống nhất, mã mẫu và dòng gốc, kèm báo cáo các dòng lỗi. Một tác vụ xuất riêng lấy ảnh chụp trạng thái từ PostgreSQL cho từng `run_id`. Manifest của ảnh chụp ghi số dòng và checksum. Ảnh chụp có thể ở trạng thái `PARTIAL` khi còn dữ liệu đang xử lý hoặc cảnh báo chờ gửi, và được xuất lại khi có biên nhận muộn. [Luồng xuất snapshot](ARCHITECTURE.md#data-warehouse-và-đối-soát) · [Tài liệu Parquet của DuckDB](https://duckdb.org/docs/stable/data/parquet/overview)

DuckDB đọc các snapshot theo mô hình chiều. Chiều gồm ngày, xe, hồ sơ pin, phiên phát, mô hình, chính sách và phiên bản nguồn. Bảng sự kiện giữ cấp chi tiết riêng cho một mẫu đo, một kết quả, một đợt cảnh báo, một lần chuyển giao và một lần thử gửi. Bảng liên kết bằng chứng cho phép một đợt tham chiếu nhiều dự đoán mà vẫn đếm là một đợt. **Gold** gồm các view `mart.vehicle_hourly` để xem số mẫu, tỷ lệ bất thường và thống kê V/T theo giờ, `mart.model_hourly` để theo dõi suy luận theo phiên bản, `mart.dataset_quality` để xem lần kiểm tra gần nhất và `mart.delivery_daily` để đối chiếu gửi nhận. Kho và các mart được truy vấn trong DuckDB. Tab **Kết quả IFD** trên web đọc API nghiệp vụ. [SQL mô hình chiều và mart](../../DATABASE/warehouse/battery/marts.sql)

Với phiên kiểm thử từ giao diện, phép đối soát khớp 6 mẫu đo, 6 kết quả, 1 đợt cảnh báo, 3 liên kết bằng chứng, 1 lần chuyển giao và 1 lần thử có ACK giữa PostgreSQL, Parquet và DuckDB. Biên nhận trong phép thử đến từ bộ nhận mô phỏng. [Kết quả đối soát warehouse](evidence/integrated-warehouse.json)

Truy vấn dưới đây trên [kho DuckDB cục bộ](../../DATA/battery/warehouse/fleet.duckdb) trả `DEMO-EV-001` với 6 mẫu đã đánh giá, trong đó 3 mẫu được gắn nhãn bất thường. Mart chuyển giao trả 1 đợt, 1 lần chuyển giao, 1 ACK và 1 lần thử gửi.

```sql
SELECT vehicle_id, samples, assessed, anomalous
FROM mart.vehicle_hourly;

SELECT alert_episodes, deliveries, acked, attempts
FROM mart.delivery_daily;
```

### Thiết kế API

API là hợp đồng giữa màn hình, dịch vụ pin và bên nhận kết quả. FastAPI công bố hợp đồng OpenAPI theo nhóm tài nguyên dưới `/api/v1`. Mỗi tài nguyên có mã riêng, thời gian được chuẩn hóa UTC và màn hình hiển thị UTC+7. Tệp nhập đi qua multipart. Các yêu cầu, phản hồi dữ liệu và lỗi sử dụng cấu trúc được mô tả trong OpenAPI. [Swagger bản local](http://localhost:58400/docs) · [Đặc tả OpenAPI trong repo](openapi/battery-api.json)

| Luồng | Hợp đồng và cách sử dụng |
|---|---|
| Đăng nhập quản trị | `POST /api/v1/auth/login` cấp phiên cookie HttpOnly. `GET /api/v1/auth/me` kiểm tra phiên và vai trò. Các yêu cầu thay đổi dữ liệu kiểm tra origin, CSRF và quyền ở backend. |
| Nhập dữ liệu | `POST /api/v1/datasets/import` nhận tệp, `source_id`, `dataset_name`, `version_tag`, trả HTTP `202` cùng `job_id`, `dataset_version_id` và `status_url`. Màn hình đọc `GET /api/v1/jobs/{id}`, mở `GET /api/v1/datasets/{id}/quality-report` rồi gọi `POST /api/v1/datasets/{id}/publish` khi người dùng công bố. |
| Phát lại | `POST /api/v1/replay-runs` tạo phiên từ bộ đã công bố, chuỗi, cặp xe/pin và tốc độ. Hệ thống chốt cấu hình và trả mã để đọc `GET /api/v1/replay-runs/{id}`. Nhập tệp và tạo replay hỗ trợ `Idempotency-Key`. Một khóa dùng lại với nội dung khác trả `409`. |
| Tra cứu | `GET /api/v1/telemetry` và `GET /api/v1/predictions` lọc theo xe, pin, phiên, thời gian và phân trang bằng cursor. `GET /api/v1/predictions/{id}/evidence` phục vụ **Xem mẫu**. Tham số `include_replay=true` đưa dữ liệu phát lại vào phạm vi tra cứu. |
| Cảnh báo và tích hợp | `GET /api/v1/alerts/{id}/deliveries` cho xem lần thử và biên nhận. API nội bộ `GET /api/v1/internal/battery-assessments` giới hạn quyền đọc theo xe/pin, kèm trạng thái độ mới dữ liệu. Đường gửi `POST /api/v1/fleet/battery-events` đã được thử với bộ nhận mô phỏng và biên nhận theo `delivery_id`. |

### Bằng chứng thực nghiệm

| Nội dung | Kết quả và phạm vi |
|---|---|
| Chất lượng dữ liệu và luồng online | CSV normal có 82.821 dòng hợp lệ, 0 lỗi, 9 chuỗi. Một phiên lấy 50 mẫu chạy qua Kafka và IFD đã huấn luyện, ghi đủ 50 kết quả bình thường. [Lượt chạy tích hợp](evidence/integrated-normal.json) |
| Độ trễ và bảo toàn sự kiện | Bài thử tải của pipeline dùng 100 xe mô phỏng gửi một sự kiện/giây trong 15 phút với 6 consumer. Đối soát đủ 90.000 sự kiện, backlog cuối bằng 0, p95 từ lúc gửi đến xác nhận commit DB là 1,437 giây. Ca khởi động lại consumer được kiểm thử riêng. [Kết quả tải](evidence/benchmark-100-batch-full.json) · [Ca khởi động lại](evidence/TC-P05.json) |
| Chất lượng IFD | So sánh bốn bộ phân loại trên cùng test của hai xe mô phỏng giữ riêng. Kết quả đo phân lớp theo bốn proxy có kiểm soát. [Kết quả mô hình](../../AI/battery/evaluation/metrics.json) |
| Cảnh báo và warehouse | Fixture sáu dòng tái hiện một đợt cảnh báo, một biên nhận mô phỏng và ảnh chụp đối soát đủ bản ghi. [Kiểm thử trên web](evidence/integrated-browser.json) · [Đối soát kho](evidence/integrated-warehouse.json) |

## Khi giảng viên hỏi sâu

- **Dữ liệu này có đo trên xe thật không?** Dữ liệu em dùng là số đo cell mô phỏng. PyBaMM tạo chuỗi cơ sở, còn các proxy tạo dấu hiệu đã biết để đánh giá bước phân lớp. Một tập đo độc lập có nhãn sẽ giúp em kiểm tra khả năng áp dụng trên xe thật.
- **Vì sao chọn điện áp và nhiệt độ?** Hai đại lượng phản ánh trực tiếp các dấu hiệu em dựng ở thí nghiệm hiện tại và có sẵn trên cả các chuỗi nền lẫn biến thể. Em giữ cùng bộ đặc trưng khi so sánh các thuật toán và khi đưa model lên worker.
- **F1 bằng 1 có phải do rò rỉ dữ liệu?** Em chia theo xe, giữ chuỗi gốc và mọi biến thể trong cùng một tập và kiểm tra dấu vân tay của chuỗi nền. Kết quả vẫn có thể cao vì các proxy làm thay đổi trực tiếp hai đặc trưng. Thử nghiệm độc lập là bước cần để phân biệt khả năng học dấu hiệu với khả năng tổng quát hóa.
- **Vì sao dùng cả PostgreSQL và warehouse?** PostgreSQL phục vụ ghi sự kiện, truy xuất bằng chứng và theo dõi trạng thái đang chạy. Kho DuckDB dùng ảnh chụp nhất quán để tổng hợp theo giờ, xe và phiên bản. Một ảnh chụp có số dòng và checksum giúp em tái lập báo cáo.
- **Cảnh báo đã qua hệ thống điều phối chưa?** Em đã kiểm tra hợp đồng gửi nhận với bộ nhận mô phỏng, có `delivery_id`, lịch sử gửi và biên nhận. Kết nối với backend điều phối thật là bước tích hợp tiếp theo.
