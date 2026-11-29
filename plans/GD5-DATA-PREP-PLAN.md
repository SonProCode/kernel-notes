# Kế hoạch chuẩn bị dữ liệu cho GĐ5 — đã duyệt triển khai

Ngày lập: 28/11/2026, giờ Việt Nam. **Người dùng đã duyệt triển khai ngày 30/11/2026.** Phạm vi được duyệt là chuẩn bị dữ liệu theo bản sửa sau nghiên cứu; chưa bao gồm train detector, chọn ngưỡng hoặc chạy thêm thí nghiệm. Tiến độ và kết quả thực xem [hướng dẫn triển khai](../Testbed_Online_Boutique/data-prep/README.md).

**Kết quả ngày 30/11/2026:** đã xử lý đủ 24 case và 3.085.301 sự kiện, tạo bốn cấu hình với 335.308 hàng đặc trưng; kiểm tra dữ liệu đã đạt. [Báo cáo nghiệm thu và giới hạn](../Testbed_Online_Boutique/data-prep/RESULTS.md). Bộ quản trị hợp lệ cũ được chuẩn bị riêng, không tăng cohort chính lên 25. Chưa triển khai detector.

**Cập nhật nghiên cứu 29/11/2026:** đã đối chiếu năm công trình xuất bản; xem [căn cứ về đơn vị phát hiện và cửa sổ](research/GD5-WINDOW-LITERATURE.md). Đề xuất một Pod × 10 giây không chồng lấn trước đây được chuyển thành cấu hình đối chiếu. Chưa chốt độ dài chính cho mọi nhóm hành vi.

## 1. Mục tiêu và phạm vi được đề xuất

Biến bộ log đã hậu kiểm của GĐ4 thành dữ liệu có thể sử dụng để xây luật phát hiện và đặc trưng anomaly detection. Phần việc này tạo bộ dữ liệu, tài liệu và kiểm tra chất lượng; việc xây/tinh chỉnh detector thuộc bước tiếp theo sau khi nghiệm thu dữ liệu.

Căn cứ đề cương: mục 3.1 yêu cầu đề xuất đặc trưng; mục 7.2–7.3 đề xuất đặc trưng theo cửa sổ và nhóm network/process/file/service graph; lịch GĐ5 tuần 15–18 là “Xây dựng rule-based detection và đặc trưng anomaly detection”. ML/graph là hướng mở rộng, không phải điều kiện bắt buộc ngay trong bước chuẩn bị.

Phạm vi mặc định khi duyệt:

- Xử lý offline bản dữ liệu trong repo, trên máy phân tích; một run tại một thời điểm, đọc theo dòng.
- Giữ nguyên raw, manifest, receipt, nhãn và report lịch sử. Mọi bản chuyển đổi ở thư mục derived riêng.
- Không sửa cluster, policy, collector hoặc bộ sinh tải. Không tự chạy lại 24 lượt.
- Không train mô hình, chọn ngưỡng cảnh báo, đánh giá điểm detector trên test hoặc bật chặn tự động trong gói này.
- Nếu phát hiện thiếu bằng chứng, dừng phần bị ảnh hưởng và báo rõ; không tạo dữ liệu giả để qua kiểm tra.

## 2. Đầu vào được chốt

Cohort chính lấy **đúng 24 case** trong:
`Testbed_Online_Boutique/runs/batch-repeats-20261128T035224Z-2912209/batch.json`.

Cohort gồm 18 lượt chính, mỗi S0–S5 ba lượt, cùng sáu đối chứng S4/S5. Năm case kế thừa từ v1 đã hậu kiểm và 19 case chạy mới phải được ghi nguyên provenance; không tính thành 24 lần thu mới liên tục.

Kiểm kê đã có:

| Nhãn sự kiện gốc | Số dòng |
| --- | ---: |
| normal | 1.274.208 |
| attack | 6.038 |
| unknown | 1.805.055 |
| Tổng | 3.085.301 |

Đây là số bản ghi qua toàn bộ pha, không phải số request hay số mẫu huấn luyện cuối. Schema sự kiện hiện có v4/v5/v6; không nhầm với phiên bản manifest.

Các nguồn đi cùng mỗi run: dataset.tar.gz, manifest, timeline, quality, snapshot Boutique/Service/EndpointSlice, policy, agent/metric, receipt và application diagnostics nếu có.

Nguồn tham chiếu:

- [Kết quả cuối](../Testbed_Online_Boutique/experiments/REPEATS-FINAL.md).
- [Kiểm kê cuối](../Testbed_Online_Boutique/experiments/audits/repeats-final-inventory-20261128.json).
- [Bản đồ schema hiện tại](../Testbed_Online_Boutique/experiments/FEATURE-SCHEMA-MAP.md).
- [Ma trận giao tiếp đã xác định](../Testbed_Online_Boutique/experiments/expected-communications.csv).

Các nhóm không nhập vào cohort chính:

| Nhóm | Cách giữ |
| --- | --- |
| Pilot/smoke cũ | Phát triển parser, regression hoặc phân tích phụ; không cộng vào số lượt chính |
| Failed/interrupted, gồm S5 control v1 | Quarantine và nhật ký sự cố; không đổi thành completed |
| S0 GĐ3/schema cũ | Tham chiếu lịch sử, không trộn vào baseline GĐ5 |
| Quản trị hợp lệ đã có | Tập thử bổ sung riêng, không trộn vào test chính hoặc coi là blind test |

Tập quản trị hợp lệ đề xuất dùng run `s0-s5-control-20261125T115338Z-2022595`: shell/Python GET health endpoint được cho phép. Mẫu này đã được xem trong phát triển nên chỉ có giá trị kiểm tra báo nhầm bổ sung. Nó chưa đại diện đầy đủ các thao tác wget/nmap/đọc file hợp lệ ngoài thực tế.

## 3. Các bước và đầu ra

| Bước | Công việc | Đầu ra để kiểm tra | Điều kiện qua bước |
| --- | --- | --- | --- |
| 0 | Chốt cohort, split và protocol xử lý | preparation-protocol.yaml, run-registry.json, split-manifest.json | Đúng 24 case duy nhất, sáu cặp; ghi năm case kế thừa, 19 case mới |
| 1 | Kiểm tra và chuẩn hóa sự kiện | canonical/events.ndjson.gz, event-schema.json, coverage-report.json | Mỗi dòng có nguồn raw; không mất/nhân bản dòng âm thầm; field missing có lý do |
| 2 | Hậu kiểm nhãn, phân pha, unknown | ground-truth/, label-audit.md, quarantine/ | Không dùng cảnh báo detector để gán nhãn; nhãn mới có căn cứ và version riêng |
| 3 | Giữ đầu vào sự kiện và tạo các cấu hình feature để đối chiếu | canonical/events.ndjson.gz, windows/<config>/*.parquet, feature-catalog.md, feature-allowlist.json | Có định nghĩa W/S/đơn vị; feature dùng dữ liệu quan sát được, không có trường từ receipt/nhãn hoặc tên actor |
| 4 | Kiểm tra tập dữ liệu và baseline train | train/validation/test manifests, quality-report.json | Không giao run/cặp giữa tập; mọi fit chỉ dùng train |
| 5 | Đóng gói và hướng dẫn | DATASET-CARD.md, README.md, SHA256SUMS, report tổng hợp | Lệnh chạy lại, provenance, tiêu chí đạt và hạn chế đầy đủ |

Thứ tự split được chốt ở bước 0, trước phân tích phân phối để chọn baseline hoặc ngưỡng. Không nhìn kết quả detector trên test rồi thay cách chia.

## 4. Chuẩn hóa sự kiện mà vẫn giữ bằng chứng

### 4.1. Tạo một bản chuẩn hóa chung có version

Một dòng normalized gốc tương ứng một dòng canonical trong đường xử lý chính. Các cột bổ sung gồm:

- Thời gian UTC có độ chính xác nanosecond khi nguồn có; giữ chuỗi gốc, không dùng float làm mất độ chính xác biên.
- event_type thống nhất: process_exec, process_exit, tcp_connect_attempt, tcp_send, file_read_permission.
- Ngữ cảnh quan sát: node, namespace, Pod UID, workload, container, binary, PID/exec identity khi có.
- Socket nguồn/đích, cổng, hướng gửi và kết quả ánh xạ Service.
- bytes_requested và trạng thái thiếu dữ liệu.
- Trường file/return khi policy ghi nhận.
- Provenance: run, source batch, schema gốc, raw member/raw line, hash nguồn và converter version.

Trường provenance phục vụ truy vết, không tự trở thành feature.

Giữ nguyên nhãn/evidence/phase gốc ở lớp ground truth. Nếu cần chỉnh nhãn dẫn xuất, lưu riêng original_label, derived_label, lý do và version; không ghi đè lịch sử.

### 4.2. Bổ sung từ raw đúng khả năng quan sát

- bytes_requested thiếu ở bản v4/v5 chỉ được lấy từ đối số tcp_sendmsg tương ứng trong raw; không suy từ payload receipt.
- Chuẩn hóa IPv4-mapped IPv6 trước khi tra Service/EndpointSlice.
- Ánh xạ đích theo **IP và cổng**, dùng snapshot của đúng run. Gửi TCP về cổng client tạm không tự trở thành cạnh gọi Service ngược.
- Tách đích thành Service đã ánh xạ, IP node/host của lab, đích khác và unresolved. Không gọi mọi IP ngoài Pod network là Internet.
- Hook tcp_connect hiện cho biết lần thử; không tạo feature “tỷ lệ kết nối thất bại” từ receipt hoặc mặc định suy thành kết nối thành công.
- bytes_requested là lượng yêu cầu gửi ở kernel hook, không phải byte đã truyền thành công hoặc payload ứng dụng.
- File policy chỉ theo dõi các đường dẫn nhạy cảm đã cấu hình; không gọi đây là quan sát toàn bộ hoạt động file của container.
- Không coi process_exec=0 là không có process đang chạy: process có thể đã khởi động trước cửa sổ.

Đếm thêm loại event có trong raw nhưng không đi vào normalized của từng schema. Nếu phát hiện một loại bị bỏ có hệ thống, ghi vào coverage report và bảng raw-only riêng với nhãn unknown. Không âm thầm thêm vào cohort chính, không biến “parser không thu trường” thành số 0. Feature không đủ độ phủ đồng đều sẽ bị loại khỏi feature set chính hoặc giữ ở nhánh phân tích phụ có điều kiện rõ ràng.

### 4.3. Đối soát số lượng

Đối soát 3.085.301 dòng và ba tổng nhãn gốc ở tầng ingest trước các lọc dẫn xuất. Mọi chênh lệch sau đó phải có bảng giải thích: pha không đủ điều kiện, cửa sổ biên, unknown, missing, duplicate chính xác, hoặc dữ liệu bổ sung ngoài đường chính.

Không xóa các lần send giống nhau chỉ vì chúng có cùng binary/socket/feature: đó có thể là traffic hợp lệ lặp lại. Dùng raw reference và fingerprint bản ghi để kiểm tra trùng chính xác; không deduplicate bằng vector feature.

## 5. Quy tắc chọn pha, nhãn và cửa sổ

### 5.1. Pha đưa vào bộ chính

| Loại run | Khoảng được xét |
| --- | --- |
| S0 nghiệp vụ | measurement 900 giây |
| S1–S5 | Từ pre_attack qua action tới hết recovery |
| S0 đối chứng S4/S5 | Từ pre_attack qua measurement tới hết recovery |
| Setup/warm-up/finalize | Giữ trong canonical và báo cáo; không dùng làm mẫu chính |

Không dùng phase làm feature. Detector thực tế không được biết lịch “đang attack”.

### 5.2. Đơn vị phát hiện và các mẫu thống kê đề xuất

**Giữ sự kiện canonical làm đầu vào cho luật theo sự kiện; không buộc mọi luật chờ đóng cửa sổ.** Với đặc trưng thống kê, group key phục vụ kỹ thuật là run + Pod UID + cấu hình + mốc cập nhật UTC. W là độ dài lịch sử, S là bước cập nhật; khoảng xét ở mốc t là [t-W, t), cùng lưới UTC giữa hai node. Không trộn sự kiện của hai run hoặc hai Pod UID vào một mẫu.

Khảo sát nhỏ được đề xuất: T10 (W=10, S=10 giây) làm đối chiếu bản cũ; R5/R10/R30 (W=5/10/30, S=1 giây) làm lịch sử trượt. Bước 1 giây là lựa chọn thử của dự án, không gán cho bài R23. Chưa coi cấu hình nào tối ưu. Xem căn cứ và tiêu chí so sánh trong [bản nghiên cứu](research/GD5-WINDOW-LITERATURE.md).

Gói chuẩn bị chỉ xuất dữ liệu/QA/chi phí cho các cấu hình; việc chọn W/S bằng khả năng phát hiện, báo nhầm và độ trễ cần detector ở bước GĐ5 tiếp theo, dùng train/validation. Không tối ưu trên test. Các hàng trượt chồng lấn không phải những lần thực nghiệm độc lập; không cộng số event của chúng làm tổng event duy nhất.

Nhãn window được tính lại từ event đã xác nhận; không sao chép window label cũ nếu mốc chia cửa sổ khác.

- Có ít nhất một event attack đã xác nhận: window=attack, giữ số event của từng nhãn trong ground truth để giải thích.
- Không có attack và tất cả event được xác nhận normal: window=normal.
- Có unknown nhưng không có attack: window=unknown, giữ để phân tích; không đưa vào bài đánh giá nhị phân chính.
- Feature được tính từ **tất cả event quan sát trong window**, kể cả unknown, trước khi xét nhãn. Không xóa unknown khỏi feature dựa vào đáp án.
- Window giao giữa pre/action/recovery vẫn hợp lệ vì tất cả các pha này thuộc khoảng đánh giá; có attack evidence thì mang nhãn attack.
- Loại window bị cắt bởi mép khoảng đánh giá hoặc đi qua phần setup/warm-up/finalize khỏi tập chính; ghi rõ số lượng.

Áp dụng lại các quy tắc nhãn cho từng cấu hình. Nhãn attack của một lịch sử trượt nói rằng lịch sử đó chứa bằng chứng attack, không khẳng định hành vi attack mới tại mốc cập nhật. Chưa đủ W giây lịch sử hoặc có khoảng mất capture thì đánh dấu/loại có hạch toán. Báo độ phủ riêng và khoảng đánh giá chung giữa các cấu hình, tránh so sánh chỉ dựa trên các đoạn thời gian khác nhau.

Ví dụ một window có 20 tcp_send nền và 2 lần thử TCP đã xác nhận S1: feature phải phản ánh đủ các sự kiện quan sát, nhãn attack. Không biến thành “2 request” và không bỏ 20 sự kiện nền để làm tín hiệu rõ hơn.

### 5.3. Khoảng trống và cửa sổ không có event

Chỉ tạo zero-event window nếu có căn cứ Pod hoạt động và capture đủ trong khoảng đó từ snapshot/guard/manifest. Thiếu sự kiện do không quan sát được phải ghi missing/unknown, không điền tất cả bằng 0.

Zero-event window chỉ được gán normal khi có căn cứ bối cảnh normal độc lập, chẳng hạn measurement S0 đã xác nhận. Với khoảng sống/capture chưa chứng minh được, không suy ra nhãn.

Báo cáo ghi riêng độ phủ thời gian, window có event và window idle hợp lệ. FPR về sau phải nêu rõ mẫu số và độ phủ; không gọi FPR trên event-bearing windows là FPR của toàn bộ thời gian vận hành.

### 5.4. Kiểm tra nhãn

Kiểm tra máy trên 100% các bản ghi/cửa sổ được xét. Kiểm tra mẫu có thể đọc được bằng seed cố định:

- Ít nhất 10 attack windows cho mỗi S1–S5, hoặc toàn bộ nếu nhóm có ít hơn.
- Ít nhất 30 normal windows trải qua S0 và đối chứng.
- Ít nhất 30 unknown windows trải theo phase/node/schema.
- Các biên pre/action/recovery được đối chiếu receipt và raw, gồm trường hợp cửa sổ có cả normal/attack/unknown.

Số mẫu QA thực tế và lý do thiếu phải được ghi. Các mẫu QA phục vụ kiểm nhãn, không dùng để điều chỉnh ngưỡng detector trên test.

Không dự kiến chuyển toàn bộ 1.805.055 unknown sang nhãn khác. Nếu quy tắc gốc quá bảo thủ và có bằng chứng để gán lại một phần, phải nêu quy tắc độc lập, lập bảng trước/sau và lưu version; không dùng chính kết quả detector làm bằng chứng.

## 6. Feature v1 được đề xuất

Giữ khoảng 20–30 feature đơn giản, tùy độ phủ thực tế. Chốt danh sách trước khi dùng test để đánh giá detector.

| Nhóm | Feature quan sát được đề xuất | Dùng chuẩn bị cho |
| --- | --- | --- |
| Network | Số lần thử TCP, số IP/cổng/Service đích khác nhau, số đích ngoài danh mục Service, số tcp_send, tổng/rate bytes_requested | S1, S4, S5 |
| Process | Số exec/exit, số binary khác nhau, số exec shell/công cụ mạng theo danh mục, độ lệch binary so với baseline train nếu đủ dữ liệu | S3 |
| File | Số file_permission event cho nhóm đường dẫn nhạy cảm được theo dõi; số return cho phép/từ chối khi nguồn có | S3 |
| Quan hệ Service | Cạnh quan sát theo đích Service, số cạnh trái ma trận khai báo, số Service nhạy cảm bị truy cập | S2 và ngữ cảnh Zero Trust |

Điều kiện sử dụng:

- Feature chỉ dựa vào kernel/Kubernetes metadata thực có, hoặc prior ma trận giao tiếp đã khai báo độc lập.
- Thông tin từ actor/client/receiver receipt, api_method_from_receipt, grpc_code_from_receipt, http_status_from_receipt, payload checksum/size từ receipt chỉ dùng làm ground truth/đối soát.
- Không đưa latency/request count từ Locust vào feature eBPF nếu nguồn triển khai detector chưa có telemetry ứng dụng tương ứng.
- Từ TCP chỉ kết luận được truy cập mạng tới payment, không nhận diện chắc chắn phương thức Charge. API-level detection cần nguồn L7 độc lập bổ sung, ngoài phạm vi gói này.
- Không dùng syscall tổng quát nếu policy hiện tại không thu; không tạo cột “mọi syscall” bằng số 0.
- Các missing flag và feature phải được kiểm tra xem có đang vô tình mã hóa schema/batch thay vì hành vi hay không.

### 6.1. Ngăn mô hình học mẹo từ testbed

Không đưa trực tiếp vào X: run_id, scenario_id, operation_id, phase, label/evidence, schema_version, source_batch, tên Pod/actor ngẫu nhiên, Pod UID, exec_id, fixture marker/hash, receipt fields hoặc timestamp tuyệt đối.

Các trường này vẫn có ở metadata để trả cảnh báo và truy vết. Tách metadata/ground truth khỏi feature allowlist; không đưa nguyên bảng vào mô hình.

Tên kiểu gd4/s1/s5 hoặc trường is_actor không được dùng làm bằng chứng phát hiện. Không dùng quy tắc “Pod mới/không ánh xạ được = attack”. Role Service dùng cho rule phải suy từ Kubernetes metadata/ma trận quyền, không lấy source_role hoặc expected_allowed_caller trong nhật ký kịch bản làm feature.

Vì attack đang được mô phỏng trong Pod actor tạm, phải ghi hạn chế đó; kết quả chưa chứng minh phát hiện được mọi Pod ứng dụng thật bị khai thác.

### 6.2. Baseline

Danh sách mới/cũ, quantile, encoder, scaler và imputer nếu cần chỉ fit bằng train. Baseline anomaly chỉ fit các window normal đủ điều kiện trong train; không fit bằng attack/unknown hoặc toàn bộ 24 run.

Có thể xuất thống kê train normal để chuẩn bị thiết kế rule ở GĐ5. Gói này chưa chọn threshold phát hiện. Ma trận quyền khai báo được giữ riêng với đồ thị học từ baseline: cạnh chưa thấy trong train không tự động đồng nghĩa bị cấm.

## 7. Chia tập đề xuất: theo ba vòng, không theo dòng

| Tập | Run theo vòng | Số run | Mục đích |
| --- | --- | ---: | --- |
| Train | Toàn bộ vòng 1 | 8 | Fit baseline/preprocessing, phát triển ban đầu |
| Validation | Toàn bộ vòng 2 | 8 | Chọn ngưỡng/tham số khi xây detector ở bước sau |
| Test | Toàn bộ vòng 3 | 8 | Đánh giá cuối theo run sau khi chốt detector |

Mỗi tập có S0, S1, S2, S3, S4, S5 và hai đối chứng. Mọi pha/window của một run thuộc một tập; control và action cùng họ/vòng ở cùng tập. Các case kế thừa vẫn chỉ được tính một lần.

Không áp dụng tỷ lệ 80/20 ngẫu nhiên trên hơn ba triệu dòng: cách đó dễ làm các mẫu gần nhau trong cùng lượt lọt vào cả train và test.

Hạn chế cần công bố:

- Actor train ở w1, validation w2, test w1: đây không phải phép thử tổng quát hoàn toàn sang node chưa từng thấy.
- Vòng 1 gồm dữ liệu ở hai source batch; vòng 2–3 từ bản tiếp nối. Giữ source batch để phân tích confound, không dùng nó làm X.
- Số liệu tổng hợp cả ba vòng đã được công bố trước khi xây detector. Test được khóa từ giai đoạn này, không tuyên bố rằng chưa từng xem bất kỳ thông tin nào về nó.
- Các lần lặp vẫn cùng cluster/ứng dụng, không phải ba môi trường triển khai độc lập.

Tập quản trị hợp lệ nằm ngoài ba tập chính, có manifest và nhãn riêng; báo cáo là kiểm tra bổ sung đã biết, không dùng nó làm bằng chứng tổng quát về FPR ngoài thực tế.

## 8. Cấu trúc sản phẩm dự kiến

**Cập nhật khi triển khai:** canonical và nhãn được chia file theo run; Parquet chia theo config/split/run để đọc một lượt một lần và truy vết dễ hơn. Vẫn giữ nguyên cohort/split/hợp đồng feature. Cấu trúc dưới đây mô tả nhóm sản phẩm; đường dẫn thực và lệnh dùng xem README triển khai.

```
Testbed_Online_Boutique/
  data-prep/
    README.md
    prepare.py
    preparation-protocol.yaml
    schemas/
    feature-allowlist.json
    tests/
  derived/gd5-prep-v1/
    dataset-manifest.json
    run-registry.json
    split-manifest.json
    canonical/events.ndjson.gz
    metadata/
    ground-truth/
    windows/<config>/train.parquet
    windows/<config>/validation.parquet
    windows/<config>/test.parquet
    auxiliary/admin-known/
    quarantine/
    reports/quality-report.json
    reports/label-audit.md
    reports/feature-coverage.md
    previews/
    DATASET-CARD.md
    SHA256SUMS
```

Các tên trên là thiết kế, chưa phải file đã tạo. Parquet giữ kiểu dữ liệu và giảm dung lượng; có CSV/JSON preview nhỏ cho người mới đọc. Raw/receipt lịch sử không được chép vào feature vector.

Mỗi feature phải có định nghĩa, đơn vị, nguồn raw, công thức, W/S, cách xử lý missing, giới hạn và ví dụ. Ví dụ: tcp_attempt_count trong W giây khác với request rate; sensitive_file_permission_count khác với số lần đọc thành công nội dung token. Đầu vào theo sự kiện vẫn được giữ để xây luật không phụ thuộc khối thống kê.

Mỗi window truy được về run, Pod, khoảng UTC và các raw reference tạo nên nó. Dùng chỉ mục/sidecar để truy vết, tránh nhồi hàng triệu raw reference vào từng hàng Parquet.

Tài liệu hướng dẫn giải thích: chạy từ đâu, lệnh kiểm kê/build/validate, cách mở một mẫu, cách truy ngược raw, cách làm lại cùng version và cách đọc các lỗi thường gặp.

## 9. Tiêu chí nghiệm thu trước khi sang xây detector

1. Đúng 24 run duy nhất và sáu cặp; năm case kế thừa chỉ tính một lần; failed/pilot ngoài cohort được nêu rõ.
2. Checksum input khớp; chạy xong input không đổi.
3. Đối soát số dòng/nhãn ingest khớp kiểm kê; mọi loại trừ hoặc bổ sung được hạch toán.
4. Parser đọc theo dòng, không giữ toàn bộ raw JSON trong RAM. Mục tiêu peak RSS một tiến trình không quá khoảng 1 GiB trên máy phân tích; đo và báo cáo footprint thực tế trước khi mở rộng toàn bộ. Nếu không đạt, tối ưu hoặc đổi máy, không cắt dữ liệu âm thầm.
5. Trường không có bằng chứng là missing/null, không mặc định zero. Có báo cáo độ phủ theo schema, run, node và nhóm feature.
6. Không có run hay cặp đối chứng giao giữa train/validation/test; không có bản ghi raw bị chép sang hai tập; không xóa vector trùng hợp lệ để làm số liệu đẹp.
7. Feature allowlist không có trường ground truth hoặc tên actor. Kiểm thử đổi ID/scenario ở metadata không làm đổi X khi hành vi quan sát giữ nguyên.
8. Mọi fit/preprocessing chỉ dùng train; unknown không được trộn vào normal; feature tính trước quyết định chọn nhãn.
9. Window biên, khoảng mất quan sát và idle window được xử lý/đếm rõ; label audit có ví dụ đúng và sai.
10. Chạy lại cùng input/config/code tạo cùng nội dung dữ liệu và cùng split. Hash byte của file nén chỉ so khi đã cố định timestamp/metadata nén; không dùng timestamp đóng gói làm tiêu chí kết quả ngẫu nhiên.
11. Có DATASET-CARD, hướng dẫn tiếng Việt, ví dụ truy vết và hạn chế; không báo điểm detector khi detector chưa được đánh giá.

Nếu thiếu một feature tùy chọn nhưng các nhóm còn lại đủ dữ liệu, báo và đề xuất cắt feature đó có giải thích. Nếu thiếu tín hiệu cốt lõi của một kịch bản hoặc nhãn không đủ căn cứ, không tự nghiệm thu toàn bộ; nêu phạm vi và phương án bổ sung để người dùng quyết định.

## 10. Tiến độ đề xuất và cổng duyệt

Ước lượng **3–5 ngày làm việc** cho code, kiểm tra và tài liệu, không phải thời gian chạy liên tục của cluster:

- Ngày 1: chốt registry/split/protocol; parser và audit độ phủ ban đầu.
- Ngày 2–3: nhãn, cửa sổ, feature và baseline train; kiểm thử trường hợp biên.
- Ngày 4–5: đối soát toàn bộ, profiling, đóng gói, hướng dẫn và cập nhật báo cáo.

Tiến độ điều chỉnh theo độ phủ field và lượng unknown cần kiểm. Không hứa trước số window cuối hoặc phần trăm unknown sẽ được gán lại.

Sau khi duyệt kế hoạch này, triển khai tuần tự và báo hai mốc: kết quả audit/schema trước khi trích feature toàn bộ; báo cáo nghiệm thu dataset cuối trước khi xây detector. Chỉ việc thực sự làm phát sinh thay đổi phạm vi lớn hoặc cần thí nghiệm mới mới đưa ra quyết định bổ sung; không hỏi lại các lựa chọn đã được duyệt.

Tài liệu kế hoạch hiện chỉ lưu cục bộ để duyệt. Sau khi được duyệt và triển khai, đưa script/tài liệu/manifest/report/checksum lên GitHub và website. Artifact lớn được kiểm dung lượng trước khi chọn cách xuất bản; giữ đường tải và checksum rõ ràng, không giả định mọi dữ liệu dẫn xuất đều nhét vào Git.

## 11. Các quyết định đã được duyệt

- Cohort chính: 24 case đã hậu kiểm; pilot/failed riêng, admin-known là phụ trợ.
- Đơn vị: giữ luồng sự kiện; thống kê theo Pod với bốn cấu hình T10/R5/R10/R30 để đối chiếu. Chưa chốt cửa sổ chính; chọn sau bằng train/validation, không dùng test.
- Split: vòng 1 train, vòng 2 validation, vòng 3 test; mỗi tập tám run.
- Unknown: giữ riêng, không đổi hàng loạt; chỉ dùng normal/attack đủ căn cứ cho bài nhị phân chính.
- Feature: khoảng 20–30 thuộc network/process/file/Service graph, có gate độ phủ; không dùng ground truth/actor identity làm X.
- Tài nguyên/phạm vi: xử lý offline có giới hạn RAM; chưa thu thêm dữ liệu, train model hoặc áp policy.
- Bàn giao: pipeline tái lập, dataset v1, QA, tài liệu tiếng Việt và báo cáo; sau nghiệm thu mới sang module detector.
