# GĐ5: bộ luật phát hiện đầu tiên

**Bản hiện tại: [v2.1 — hậu kiểm và sửa lỗi v2](V21.md).** [V2](V2.md) bổ sung danh tính ServiceAccount và ngữ cảnh process nhưng còn một số lỗi đã được tái hiện và vá. Trang này giữ hướng dẫn/kết quả v1 để so sánh; không bản nào được gọi là test độc lập mới trên cùng dữ liệu đã biết.

**Kiểm định bổ sung:** [mục 6 của V21.md](V21.md) giải thích lỗ hổng audit chỉ đếm điểm, thí nghiệm sửa sai trên bản sao và bộ tham chiếu kiểm từng quyết định/lý do. Đọc cả báo cáo điểm số và báo cáo ngữ nghĩa trước khi sử dụng kết quả.

Bộ này **phân tích offline dữ liệu lab đã hậu kiểm**. Không cài thêm phần mềm trên VM, không tự chặn kết nối, không deploy detector live và không huấn luyện GNN/ML. Mục tiêu là có baseline đơn giản, tái lập được để biết tín hiệu nào đang hữu ích và tín hiệu nào còn thiếu.

## 1. Hai nhánh cùng mục đích nhưng đơn vị khác nhau

### Luật theo sự kiện

Mỗi sự kiện được đưa qua năm luật cố định:

| Luật | Điều kiện quan sát | Ý nghĩa/giới hạn |
| --- | --- | --- |
| shell_exec | process_exec có basename shell trong danh mục | Shell đáng kiểm tra, có thể là quản trị hợp lệ |
| network_tool_exec | exec curl/wget/nmap/nc… | Công cụ mạng có thể hợp lệ; không tự chứng minh tấn công |
| unseen_exec_binary | binary chưa có trong các exec normal của train | Baseline quan sát có thể thiếu ứng dụng đã chạy trước capture; không phải tái lập đầy đủ PROCATCH |
| sensitive_file_permission | hook file_permission có đường dẫn đã theo dõi | Quan sát permission, không chứng minh đã đọc nội dung hay đánh cắp token |
| declared_service_edge | biết vai trò nguồn và Service đích, cạnh ngoài ma trận khai báo | Nguồn chưa biết vai trò thì abstain; không kết luận Pod mới/không map được là attacker |

Danh mục shell/công cụ và ma trận giao tiếp là prior cố định. Danh sách binary chỉ học từ exec mang nhãn normal của **train**, trong pha đánh giá hợp lệ. Không đưa tên actor, scenario, receipt hoặc nhãn vào hàm dự đoán.

Ví dụ: biết nguồn là frontend và đích paymentservice, ma trận chỉ cho checkoutservice gọi payment, thì luật cạnh phát cảnh báo lệch ma trận. Nếu nguồn chưa xác định được vai trò thì ghi số sự kiện thiếu ngữ cảnh, không giả làm frontend để tạo kết quả tốt hơn. Từ TCP cũng không biết chắc đang gọi phương thức Charge.

### Luật thống kê theo cửa sổ

Nhánh này dùng bốn cột trong 25 feature đã chuẩn bị: tcp_attempt_rate, tcp_send_rate, bytes_requested_rate và distinct_destination_ports. Không đưa nguyên bảng Parquet vào detector; metadata chỉ dùng ghép kết quả.

Mỗi feature có threshold từ p99 hoặc max của train-normal, nhân với 1/2/4. Công thức cố định trước khi chấm validation: `threshold = max(statistic, 1) * multiplier`; cảnh báo nếu **lớn hơn**, không phải lớn hơn hoặc bằng. Một feature vượt ngưỡng đã đủ tạo cảnh báo OR.

Ví dụ threshold tcp_send_rate là 120 event/giây, window có 160 event/giây thì phát tín hiệu tăng hoạt động gửi. Đây là số lần hook tcp_sendmsg, không phải HTTP request/giây hoặc bằng chứng DoS. Byte là lượng yêu cầu gửi, không phải payload đã đến nơi. Cột đa dạng cổng gồm các TCP event, có cả chiều gửi trả lời; chưa phải đặc trưng chỉ riêng connect/scan.

## 2. Cách chọn cấu hình để tránh nhìn đáp án test

Protocol máy đọc được ở [protocol.json](protocol.json), được viết trước khi fit. Có **24 ứng viên**: bốn cấu hình T10/R5/R10/R30 × hai statistic × ba multiplier.

1. **fit:** chỉ dùng tám run train để lập baseline. Các thống kê window train-normal đã được hậu kiểm được dùng lại với hash nguồn. Không lấy threshold từ validation/test.
2. **select:** chấm tám run validation. Trong các cấu hình có normal-window FPR ≤1%, ưu tiên phát hiện được nhiều run attack hơn; sau đó FPR thấp hơn, thời gian tương đối sớm hơn, ít cập nhật hơn và ID cố định để phá hòa. Nếu không có cấu hình đạt ngân sách thì chọn FPR thấp nhất và ghi rõ chưa đạt, không tự nâng ngân sách.
3. Ghi `locked.json`, chứa cấu hình/ngưỡng và hash của code/model. **Khóa xong mới chạy test.**
4. **test:** chấm tám run test một lần bằng cấu hình khóa; kiểm tập quản trị hợp lệ đã biết riêng sau khóa. Không sửa threshold theo kết quả test.

Tiêu chí chọn dùng tỷ lệ **run attack có ít nhất một cảnh báo trên window attack** để bớt so sánh các số hàng positive khác nhau do W khác nhau. Đây vẫn chỉ là năm run attack ở validation, có nguy cơ overfit; chưa phải bằng chứng tổng quát. Các cửa sổ chồng lấn không độc lập. Các run lặp ở cùng một cluster và tóm tắt cohort từng được xem nên test không phải blind test.

## 3. Đọc các chỉ số đúng phạm vi

- TP: cảnh báo trùng sự kiện/window đã xác nhận attack. FP: cảnh báo trên nhãn normal. FN: attack không cảnh báo. Unknown nằm ngoài ma trận nhị phân, vẫn đếm cả số sự kiện/window và cảnh báo unknown.
- Event metrics có mẫu số là các kernel event đủ điều kiện, kể cả nhiều tcp_send. FPR event thấp không có nghĩa FPR trên thao tác quản trị thấp. Không so trực tiếp recall event với recall window.
- Window metrics chỉ trên các hàng có sự kiện đủ điều kiện, không đại diện toàn bộ thời gian vận hành hoặc Pod im lặng.
- Alert log **chưa deduplicate**. Nhiều rule có thể cùng khớp một event; một event có thể làm nhiều cửa sổ trượt cảnh báo. Không gọi số dòng alert là số cuộc tấn công.
- `attack_run_detected` nghĩa là ít nhất một cảnh báo khớp nhãn attack, không phải đã phát hiện đầy đủ mọi operation trong run. Luôn đọc theo từng S1–S5 và đối chứng S4/S5.
- `event_time_offset_seconds` chỉ là thời gian sự kiện tương đối từ bằng chứng attack đầu tiên tới điểm khớp đầu tiên. Replay có dữ liệu đã thu; **không đo độ trễ ingestion/alert của hệ thống live**.
- Ngưỡng 1% là tiêu chí lựa chọn trên validation, không bảo đảm test hoặc production đạt 1%.

S2 có thể thiếu danh tính nguồn hoặc thông tin L7. S5 attack và truyền hợp lệ có thể có cùng metadata mạng. Detector phải báo các lượt bỏ sót/báo nhầm này, không lấy receipt hay tên script làm feature để che hạn chế.

## 4. Cách chạy lại

Từ thư mục có detection/ và derived/ trên **máy phân tích**, cài dependency và kiểm thử:

```powershell
cd D:\DoAnThacSi\kernel-notes\Testbed_Online_Boutique
python -m pip install -r detection/requirements.txt
python -m unittest discover -s detection -p test_detect.py -v
```

Clone repo có kết quả v1 sẵn nên dùng output mới để giữ kết quả cũ:

```powershell
python detection/run.py fit --output detection/results/reproduction-01
python detection/run.py select --output detection/results/reproduction-01
python detection/run.py test --output detection/results/reproduction-01
```

Trên Linux dùng python3 hoặc Python trong venv tương tự. `--dataset` cho phép chỉ đường dẫn tới bộ gd5-prep-v1 đã giải nén; tập quản trị bổ sung mặc định ở derived/gd5-admin-known-20261130. Dataset, manifest và code được kiểm hash trước mỗi pha. Đầu vào hash sai hoặc code thay sau khóa làm dừng; không ghi đè output cũ hoặc âm thầm chạy lại test.

Đợt v1 fit ban đầu được chạy bằng detect.py, sau đó entrypoint run.py kiểm lại hash toàn bộ artifact và nguồn train trước khi tiếp nhận fit để chạy validation. Những lần tái lập dùng run.py ngay từ fit. Không thay giá trị feature hay threshold giữa các entrypoint.

## 5. Các file cần đọc

| File ở results/v1/ | Dùng để kiểm gì? |
| --- | --- |
| fitted.json | Danh sách binary train, prior edges, 24 ứng viên và hash nguồn |
| run-provenance.json | Hash dataset và code ở từng pha |
| validation-candidates.json | Kết quả đủ 24 ứng viên, không chỉ cấu hình được chọn |
| locked.json | Cấu hình khóa trước test và lý do chọn |
| validation-events.json | Kết quả nhánh sự kiện trên validation |
| test-events.json, test-windows.json | Kết quả giữ lại, gồm TP/FP/FN/unknown và từng run |
| auxiliary-events.json, auxiliary-windows.json | Báo nhầm trên bài quản trị hợp lệ đã biết, ngoài test chính |
| *-alerts.ndjson.gz | Từng cảnh báo với tham chiếu về raw hoặc sample_id |
| evaluation-manifest.json | Trạng thái đánh giá, hash khóa và phạm vi |

Một event alert có raw_file/raw_line để tra archive nguồn. Window alert có sample_id; dùng trình xem mẫu của data-prep để đọc lại sự kiện tạo nên window. Các file nhãn chỉ được scorer đọc sau khi rule đã quyết định; predictor chỉ nhận allowlist trường quan sát.

Đọc **RESULTS.md** cùng thư mục để xem số đo thực tế và hạn chế phát hiện. Đây là baseline đầu tiên; không đồng nghĩa đã hoàn tất mọi mục tiêu phát hiện S1–S5 hoặc policy enforcement của luận văn.
