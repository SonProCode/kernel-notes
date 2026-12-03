# Kiểm chứng v2.1 bằng dữ liệu mới

Bản cập nhật lúc **2026-12-03T10:20:16.849926+00:00** theo đồng hồ Windows quan sát. Đây là ảnh chụp trạng thái, không phải dashboard trực tiếp.

**Đang thực hiện đợt kiểm chứng mới. Chưa có kết quả hiệu quả detector cuối cùng.**

Đã thu và đóng gói **1/24 case**. Case được coordinator ghi gần nhất: `r1-s4-action`.
Heartbeat từ VM (UTC): `2026-12-03T10:22:07.204312+00:00`. Trạng thái batch: `running`.

## Mục đích của đợt này

Baseline v2.1 đã được chốt. Bước này đưa nó qua dữ liệu thu sau thời điểm đóng băng, giữ nguyên luật, danh sách binary đã học và ngưỡng R5. Toàn bộ 24 case được chạy mới; không nhập lượt lịch sử vào test và không chọn lại ngưỡng theo kết quả mới. Đây là kiểm chứng theo thời gian trên cùng lab/các họ kịch bản đã biết, chưa phải kiểm tra một loại tấn công hoàn toàn mới.

Lịch và hợp đồng đánh giá đã được [đăng ký trước khi thu](https://github.com/SonProCode/kernel-notes/commit/ac89ea9). [Protocol 24 case](../../experiments/repeat-protocol-v3.json) và [hash baseline](frozen.json) giữ căn cứ đối chiếu.

## Từ dữ liệu đến kết quả

| Bước | Điều kiện cần |
| --- | --- |
| Thu mới | S0–S5 mỗi loại ba lượt, sáu đối chứng S4/S5; warm-up và thời lượng giữ như protocol |
| Xác minh dữ liệu gốc | Verifier từng run, sáu cặp, checksum archive và cleanup cuối cùng đều đạt |
| Chuẩn hóa | Dùng lại builder đã khóa; toàn bộ run thuộc holdout; không tính baseline train mới |
| Hậu kiểm feature | Tính lại toàn bộ 25 feature bằng cách độc lập; kiểm raw/normalized/canonical và nhãn riêng |
| Chấm detector | Chạy predictor v2.1 và R5-max-x1 nguyên trạng, lưu kết quả đầu tiên |
| Hậu kiểm kết quả | Tự tính lý do từng cảnh báo, điểm số, incident, cửa sổ và mẫu số theo từng run |

S0 là traffic mua hàng bình thường. S1 thử đích/cổng; S2 gọi payment trái luồng; S3 shell/công cụ mạng/token; S4 tải phụ nhẹ; S5 gửi payload giả tới endpoint lab. Đối chứng S4/S5 giữ cấu hình tương ứng nhưng không bật thao tác can thiệp. Không có hành vi tấn công ra hệ thống bên ngoài lab.

## Cách đọc điểm số

Sự kiện kernel, cửa sổ R5 và incident là ba đơn vị khác nhau. Một run được phát hiện khi có ít nhất một TP ở nhánh high hoặc R5; điều đó không có nghĩa mọi sự kiện attack đều được tìm thấy. Notice vẫn báo riêng, vì shell hoặc công cụ mạng có thể là quản trị hợp lệ. Unknown được giữ và không đưa vào mẫu số normal/attack.

## Tự kiểm tra và tái hiện

[README từng bước](README.md) giải thích input/output, cấu hình, theo dõi systemd và cách dừng. [Biên bản khởi chạy](launch.json), [preflight cluster](preflight.json), [đồng hồ/disk các VM](node-preflight.json), [bằng chứng lượt đầu có log](first-capture.json) và [trạng thái được đọc gần nhất](status.json) được giữ riêng.

Cả ba VM báo NTP đã đồng bộ. Khi preflight, đồng hồ VM đi trước Windows quan sát khoảng 143 giây. Timeline/nhãn thực nghiệm dùng giờ VM; không chỉnh đồng hồ giữa lúc thu. Ba VM clone đang có cùng SSH host public key; khóa SSH này không được dùng để suy ra danh tính workload. Danh tính detector dựa trên Pod UID và metadata Kubernetes.

Dự kiến 5–6 giờ thu và hậu kiểm, có thể lâu hơn do xác minh/đóng gói. Chỉ kết luận hoàn tất khi trạng thái và các gate thật sự đạt, không dựa vào thời gian đã chờ. Nếu một lượt lỗi, giữ dữ liệu và dừng; không tự chạy bù để làm đẹp kết quả.

Raw archive và canonical/Parquet sẽ được phát hành bằng GitHub Release sau khi hoàn tất. Chúng được tách khỏi cây website để giữ dung lượng GitHub Pages; hiện chưa có gói kết quả cuối được xác nhận.
