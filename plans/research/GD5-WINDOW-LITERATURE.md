# Căn cứ chọn đơn vị phát hiện và cửa sổ cho GĐ5

Ngày đối chiếu: **29/11/2026, giờ Việt Nam**. Đây là nghiên cứu và điều chỉnh **bản kế hoạch chờ duyệt**, chưa phải kết quả thực nghiệm trên dữ liệu của lab. Chưa chạy pipeline, huấn luyện, thay policy hoặc chạy thêm kịch bản.

**Cập nhật 30/11/2026:** người dùng đã duyệt và phần chuẩn bị dữ liệu đã triển khai đủ 24 case; [kết quả và giới hạn thực tế](../../Testbed_Online_Boutique/data-prep/RESULTS.md). Chưa có detector hoặc lựa chọn cửa sổ tối ưu. Các diễn giải phương án dưới đây giữ bối cảnh ngày nghiên cứu; cách dùng xem [README triển khai](../../Testbed_Online_Boutique/data-prep/README.md).

## 1. Kết luận cần sửa trong bản kế hoạch

Đã có công trình xuất bản về phát hiện bất thường microservices/container bằng dữ liệu kernel và eBPF. Tuy nhiên, các nguồn dưới đây **không xác lập quy tắc chung “một Pod, một khối 10 giây không chồng lấn”** cho toàn bộ S1–S5.

Đề xuất cũ cần được hạ xuống thành **một cấu hình đối chiếu**, không coi là lựa chọn đã được chứng minh tối ưu. Hướng chuẩn bị phù hợp hơn cho lab là giữ sự kiện gốc để xây luật, đồng thời xuất các đặc trưng có lịch sử thời gian được định nghĩa rõ. Việc chọn độ dài cuối cùng phải dựa trên train/validation và chi phí thực tế.

## 2. Những bài đã kiểm tra từ nguồn sơ cấp

Các mục A–E là bài đã xuất bản tại hội nghị/tạp chí. DOI, trang hội nghị/nhà xuất bản hoặc kho của trường được dùng để kiểm tra thư mục; phần phương pháp được đối chiếu toàn văn. Bản accepted manuscript do tác giả/trường cung cấp vẫn cần trích dẫn theo thông tin bài đã xuất bản. Không dùng bài blog hoặc kết quả tìm kiếm thứ cấp làm căn cứ phương pháp.

### A. R23 — GATAKU

**Matthias Osswald và cộng sự. Anomaly Detection in Microservices Architecture Using Graph Neural Networks. IEEE PDP 2025, tr. 560–567.** DOI: `10.1109/PDP66500.2025.00085`.

Mục III-B.1.b, trang PDF 4: tính số cổng đích khác nhau theo **IP nguồn trong lịch sử trượt 10 giây**, rồi ghép đặc trưng vào dữ liệu. Đây là cửa sổ tính đặc trưng; không đủ căn cứ suy thành khối Pod không chồng lấn hoặc chu kỳ cảnh báo 10 giây. Dữ liệu thu qua Cilium/Hubble trên k3s, phù hợp tham khảo đặc trưng quét cổng.

[IEEE/DOI](https://doi.org/10.1109/PDP66500.2025.00085) · [Hồ sơ ZHAW, xác nhận phản biện](https://digitalcollection.zhaw.ch/entities/publication/e82969b2-920e-47eb-af3a-869b143e63a4/full) · [PDF tác giả](https://digitalcollection.zhaw.ch/server/api/core/bitstreams/15ae5877-9515-4c65-9712-aa32a2a2cc89/content).

### B. REPLICAWATCHER

**Asbat El Khairi và cộng sự. REPLICAWATCHER: Training-less Anomaly Detection in Containerized Microservices. NDSS 2024.** DOI: `10.14722/ndss.2024.24286`.

Trang PDF 4, Bảng I: khảo sát **5, 10, 30, 60 giây**; mục V-A chọn snapshot **30 giây** để so sánh các replica. Tác giả nêu đánh đổi giữa báo nhầm và khả năng cảnh báo sớm; thí nghiệm có Online Boutique. Phương pháp cần các replica cùng chức năng để so sánh, nên không thể áp nguyên vào mỗi service chỉ có một instance.

[Hội nghị NDSS](https://www.ndss-symposium.org/ndss-paper/replicawatcher-training-less-anomaly-detection-in-containerized-microservices/) · [PDF chính thức](https://www.ndss-symposium.org/wp-content/uploads/2024-286-paper.pdf).

### C. R24 — PROCATCH

**Asbat El Khairi, Andreas Peter, Andrea Continella. PROCATCH: Detecting Execution-based Anomalies in Single-Instance Microservices. IEEE CNS 2025.** DOI: `10.1109/CNS66487.2025.11194959`.

Mục IV, trang PDF 4: tạo baseline thuộc tính thực thi khi PodReady, rồi theo dõi sai khác liên tục qua Falco/eBPF; có đánh giá Online Boutique. Mục V-A chia dữ liệu thành capture 30 giây **để đánh giá**, không đồng nghĩa detector chờ hết 30 giây. Con số khoảng 0,4 giây ở V-E là thời gian tạo baseline cho một Pod, không phải độ trễ phát hiện. Phạm vi chính là bất thường thực thi.

[Hồ sơ Đại học Twente, xác nhận phản biện](https://research.utwente.nl/en/publications/procatch-detecting-execution-based-anomalies-in-single-instance-m/) · [DOI](https://doi.org/10.1109/CNS66487.2025.11194959) · [PDF tác giả](https://conand.me/publications/elkhairi-procatch-2025.pdf).

### D. So sánh nhiều độ dài cửa sổ trong eBPF

**Jorge Gallego-Madrid và cộng sự. Machine learning-powered traffic processing in commodity hardware with eBPF. Computer Networks 243 (2024), 110295.** DOI: `10.1016/j.comnet.2024.110295`.

Mục 3.1, 3.3 và 3.4 thử **1, 5, 10 giây**, đếm thông điệp theo nguồn rồi thực thi MLP trong eBPF/XDP. Đây là bối cảnh IoT, RPL/6LoWPAN và Hello Flood. Có thể tham khảo cách khảo sát độ dài và chi phí; kết quả không chứng minh 10 giây tối ưu cho Kubernetes/Tetragon.

[Bài toàn văn tại nhà xuất bản qua DOI](https://doi.org/10.1016/j.comnet.2024.110295).

### E. Kết hợp network và host telemetry

**Jeongeun Ryu và cộng sự. Hybrid Runtime Detection of Malicious Containers Using eBPF. Computers, Materials & Continua 86(3), 2026.** DOI: `10.32604/cmc.2025.074871`.

Mục 3.3 và 4.2 dùng Tetragon thu syscall, biểu diễn bằng **5-gram chồng lấn: năm syscall liên tiếp**, không phải năm giây; network flow được phân tích riêng. Bài đánh giá hai nguồn độc lập, chưa chứng minh một detector hợp nhất hoàn chỉnh. Lab hiện chỉ thu một số hook, nên chưa có đầu vào để sao chép đầy đủ chuỗi syscall này.

[Toàn văn nhà xuất bản](https://www.techscience.com/cmc/v86n3/65510/html) · [PDF chính thức](https://cdn.techscience.cn/files/cmc/2026/TSP_CMC-86-3/TSP_CMC_74871/TSP_CMC_74871.pdf).

Năm xuất bản của mục B được kiểm tra ở trang đầu PDF là **2024**. Mục E thuộc số tạp chí xuất bản **12/01/2026**, dù DOI chứa “2025”.

## 3. Giải thích cho người mới: bốn lựa chọn khác nhau

Phần này là diễn giải thiết kế cho lab, không phải khẳng định tất cả bài báo sử dụng cùng phương pháp.

### 3.1. Theo dõi cái gì?

Đó có thể là một sự kiện, một tiến trình, một container, một Pod, một IP nguồn hay một cặp service. Ví dụ, “Pod A đã thử tới 12 cổng” khác với “toàn node đã thử tới 12 cổng”: node chứa nhiều ứng dụng nên gộp theo node dễ che mất nguồn gây hành vi.

Lab nên giữ Pod UID/container/process identity để truy vết. Những ID ngẫu nhiên phục vụ ghép dữ liệu không được tự trở thành dấu hiệu attack.

### 3.2. Nhìn lại bao lâu — W?

`W` là độ dài lịch sử dùng tính đặc trưng. Ví dụ W=10 giây: tại 12:00:20, đếm các lần thử TCP trong khoảng `[12:00:10, 12:00:20)` của đúng Pod đó.

Khoảng nửa kín này gồm đầu trái, không gồm đầu phải để xử lý biên nhất quán. Không lấy sự kiện ở tương lai. Tính theo thời gian sự kiện phải phân biệt với thời điểm log đến máy phân tích.

### 3.3. Bao lâu cập nhật một lần — S?

`S` là bước cập nhật. Nó độc lập với W:

| Ví dụ thiết kế | W | S | Ý nghĩa |
| --- | ---: | ---: | --- |
| Khối không chồng lấn | 10 giây | 10 giây | Tính ở giây 10, 20, 30… |
| Lịch sử trượt | 10 giây | 1 giây | Mỗi giây nhìn lại 10 giây gần nhất |

Với cửa sổ trượt, một sự kiện có thể tham gia nhiều hàng đặc trưng. Không được cộng các hàng này rồi gọi là số sự kiện duy nhất hoặc số lần tấn công độc lập.

Ví dụ có sáu lần thử cổng lúc 12:00:09,8 và sáu lần lúc 12:00:10,2. Hai khối 10 giây có thể chia cụm này thành hai nhóm sáu. Lịch sử trượt có thể giữ đủ 12 lần trong một hàng. Đây là ví dụ minh họa tác động của biên, không phải kết quả đo của lab và cũng chưa phải ngưỡng cảnh báo.

### 3.4. Bao nhiêu sự kiện liên tiếp — K?

`K=5` có thể là năm syscall liên tiếp. Chúng có thể xảy ra trong một phần nghìn giây hoặc kéo dài hơn, tùy ứng dụng. Không đổi “5 sự kiện” thành “5 giây”. Nếu thu thiếu loại syscall thì chuỗi quan sát được cũng không đại diện đầy đủ chuỗi thực thi.

## 4. Cách áp dụng được đề xuất cho lab S0–S5

Đây là **đề xuất của dự án dựa trên đối chiếu**, chưa được đo xác nhận và không phải sao chép nguyên một công trình.

### 4.1. Hai đầu ra bổ trợ nhau

1. **Luồng sự kiện canonical có ngữ cảnh**: đầu vào cho luật theo sự kiện và truy vết. Các kiểm tra quyền/cạnh gọi, exec và file nhạy cảm không cần bị buộc chờ đóng khối 10 giây. Chưa có detector triển khai nên chưa tuyên bố phát hiện tức thời hoặc độ trễ bằng 0.
2. **Bảng đặc trưng theo lịch sử**: đầu vào cho luật thống kê và anomaly detection khi cần thấy xu hướng. Ví dụ số lần thử TCP, số cổng khác nhau, số đích khác nhau, tổng bytes_requested trong lịch sử.

Không bỏ luồng canonical sau khi tạo bảng thống kê. Không lấy số request từ receipt làm số TCP attempt; không coi bytes_requested là byte đã gửi thành công.

### 4.2. Liên hệ từng kịch bản

| Nhóm | Hướng xử lý được đề xuất | Giới hạn cần ghi |
| --- | --- | --- |
| S1 — dò quét | Đếm lần thử TCP, cổng/đích khác nhau theo Pod và lịch sử | Hook entry không chứng minh kết nối thành công/thất bại; quét chậm có thể cần lịch sử dài hơn |
| S2 — truy cập trái ma trận quyền | Luật theo cạnh quan sát và danh mục quyền độc lập, bổ sung thống kê | TCP tới service không cho biết chắc phương thức API hay mã phản hồi |
| S3 — process/file nhạy cảm | Luật theo sự kiện, binary, ngữ cảnh quyền, đường dẫn đã theo dõi | Shell/file access cũng có thể hợp lệ; phải kiểm tra quản trị hợp lệ và độ phủ policy |
| S4 — tăng tải | Rate/burst theo lịch sử, đối chiếu lượt tải hợp lệ tương ứng | Chưa được gọi là phát hiện DoS ngoài phạm vi pilot; tải cao không tự động là attack |
| S5 — truyền dữ liệu | Đích liên lạc và lượng yêu cầu gửi theo lịch sử, đối chiếu truyền hợp lệ | Kernel metadata không chứng minh nội dung là bí mật hay đủ số byte đã đến receiver |

Không dùng riêng sự kiện exec để kỳ vọng bao quát S1–S5; cũng không dùng riêng thống kê mạng để kỳ vọng bao quát hành vi file.

### 4.3. Ma trận khảo sát nhỏ, chưa chốt cấu hình chính

| Mã | W | S | Vai trò đề xuất |
| --- | ---: | ---: | --- |
| T10 | 10 giây | 10 giây | Đối chiếu với bản kế hoạch ban đầu |
| R5 | 5 giây | 1 giây | Kiểm tra lịch sử ngắn |
| R10 | 10 giây | 1 giây | Kiểm tra cập nhật dày với lịch sử trung bình |
| R30 | 30 giây | 1 giây | Kiểm tra lịch sử dài hơn và sự pha loãng hành vi ngắn |

Bước 1 giây là lựa chọn khảo sát của dự án, **không gán cho R23**. Chỉ mở rộng thêm W=1 hoặc W=60 khi train/validation cho thấy lý do và còn ngân sách tính toán. Không tạo hàng loạt tổ hợp rồi chọn cấu hình đẹp nhất trên test.

Lưới cập nhật UTC cố định; nhóm theo run và Pod UID. Mỗi cấu hình dùng cùng khoảng đánh giá, cùng input, cùng cách xử lý thiếu dữ liệu. Tính cả count và rate với đơn vị được công bố; không so ngưỡng count của W=5 trực tiếp với W=30.

Khi chưa đủ W giây lịch sử trong khoảng đánh giá hợp lệ, đánh dấu chưa đủ lịch sử và hạch toán phần bị loại. Báo thêm kết quả trên **khoảng thời gian chung** giữa các cấu hình để tránh cấu hình được lợi chỉ vì loại bỏ nhiều đoạn khó hơn. Không nối qua hai run/Pod, khoảng mất capture hoặc dùng warm-up bị loại để âm thầm bù mẫu chính.

### 4.4. Chọn bằng số liệu nào, vào lúc nào?

**Trong bước chuẩn bị dữ liệu:** kiểm tra coverage, missing, số hàng/Pod, tỷ lệ cửa sổ có nhãn hỗn hợp, ảnh hưởng biên, thời gian trích xuất và peak RAM. Những kiểm tra này chưa chứng minh detector tốt.

**Sau khi xây detector trong GĐ5:** dùng train để thiết lập baseline và dùng validation để chọn W/S/ngưỡng theo khả năng phát hiện, báo nhầm và độ trễ; công bố kết quả theo từng kịch bản và theo run. Khi đánh giá tải hợp lệ/truyền hợp lệ phải đối chiếu đúng cặp.

Với luật theo sự kiện, đo từ sự kiện tấn công đủ bằng chứng tới cảnh báo đầu tiên. Nếu dùng mốc khởi động actor thì phải báo riêng vì actor có thể chưa thực hiện hành vi gây hại. Tách event time, ingestion time và alert time khi có; ghi giới hạn đồng bộ giờ. Một phép replay offline chưa tự chứng minh độ trễ vận hành của hệ thống live.

Không mặc định độ trễ phát hiện bằng W: còn phụ thuộc bước cập nhật, tín hiệu tích lũy, ngưỡng và độ trễ log. Ngược lại, S=1 cũng không bảo đảm phát hiện trong một giây.

**Test giữ nguyên theo split đã đề xuất**; không dùng điểm detector trên test để quay lại chọn cửa sổ. Kết quả test chỉ có sau khi chốt quy trình. Ba lượt mỗi kịch bản là ba lượt thực nghiệm; các cửa sổ chồng lấn không biến chúng thành hàng nghìn lần đo độc lập.

### 4.5. Nhãn và leakage

- Feature tính từ tất cả sự kiện quan sát đủ điều kiện, trước khi chọn nhãn. Không dùng label để lọc bớt nền/unknown khỏi input.
- Mỗi cấu hình tính lại nhãn trên đúng khoảng lịch sử của mình, theo quy tắc đã công bố. Nhãn “attack” của lịch sử có thể còn tồn tại sau khi hành vi vừa kết thúc; nó mô tả **lịch sử có bằng chứng attack**, không khẳng định tấn công mới xảy ra tại mốc chấm điểm.
- Không có attack và còn unknown thì không tự gán normal. Thiếu capture không được điền bằng 0.
- Cửa sổ trượt của một run phải cùng một split. Không random-split các hàng cửa sổ chồng lấn.
- Actor tạm, tên kịch bản, schema và tên file receipt không được làm feature. Ghi giới hạn về sự khác biệt actor và Pod nghiệp vụ.

## 5. Cách viết vào luận văn

Có thể dùng đoạn diễn giải sau sau khi thống nhất kế hoạch; thay phần kết quả lựa chọn bằng số đo thực khi đã hoàn thành:

> Nghiên cứu phân biệt phát hiện theo sự kiện với tổng hợp đặc trưng theo lịch sử thời gian. Các công trình liên quan sử dụng những đơn vị quan sát khác nhau, vì vậy đề tài không giả định một độ dài cửa sổ phù hợp cho mọi nhóm hành vi. Đối với đặc trưng thống kê, đề tài dự kiến khảo sát lịch sử 5, 10 và 30 giây, đồng thời so sánh cập nhật trượt với khối không chồng lấn. Cấu hình sẽ được lựa chọn trên tập phát triển dựa vào báo nhầm, khả năng phát hiện, độ trễ và chi phí; tập test được giữ riêng. Sự kiện chuẩn hóa vẫn được bảo toàn để xây luật và truy vết.

Đoạn này mô tả **phương án**, chưa được viết thành “đã chứng minh” hoặc “đã đạt”. Khi đưa vào luận văn, trích các mục A–E theo đúng phần thực sự sử dụng; không dùng kết quả accuracy của bài khác làm kết quả của lab.

## 6. Tài liệu lưu cục bộ và việc còn chờ duyệt

Thư mục đọc PDF: `D:/DoAnThacSi/TaiLieu_GD5_Window/`. Manifest tải ghi rõ URL, số trang, SHA-256 và trạng thái. Chỉ file có header `%PDF` và được parser mở thành công mới ghi là đã tải PDF. Bản preprint arXiv tải bổ sung không được tính vào năm công trình đã xuất bản ở trên.

PDF cá nhân không được tự đưa lên repo/website. Với mục chưa tải được, giữ link nguồn và trạng thái thiếu, không thay HTML thành file mang đuôi PDF.

Liên kết trở lại [kế hoạch GĐ5](../GD5-DATA-PREP-PLAN.md). Các thay đổi ở đây chỉ điều chỉnh thiết kế để người dùng xem xét. Chưa có script chuẩn bị dữ liệu mới, dataset dẫn xuất hay detector được triển khai trong lượt nghiên cứu này.
