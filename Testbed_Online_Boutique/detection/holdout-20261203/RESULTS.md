# Kiểm chứng v2.1 bằng dữ liệu mới

Bản cập nhật lúc **2026-12-03T16:33:24.440572+00:00** theo đồng hồ Windows quan sát. Đây là ảnh chụp trạng thái, không phải dashboard trực tiếp.

**Đã hoàn tất thu mới, chuẩn bị dữ liệu và hậu kiểm kết quả detector.**

Đã thu và đóng gói **24/24 case**. Case được coordinator ghi gần nhất: `r3-s5-action`.
Heartbeat từ VM (UTC): `2026-12-03T15:40:17.996679+00:00`. Trạng thái batch: `completed`.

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

## Kết quả đã qua hậu kiểm

Có tín hiệu TP ở **15/15 run attack** theo quy tắc high OR R5 đã chốt.

| Nhánh / đơn vị | TP | FN | FP | TN | Recall | FPR |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| High / sự kiện | 159 | 5468 | 0 | 1249403 | 2.83% | 0.00% |
| Notice / sự kiện | 45 | 5582 | 0 | 1249403 | 0.80% | 0.00% |
| R5 / cửa sổ | 484 | 305 | 0 | 92582 | 61.34% | 0.00% |

Tham chiếu đã kiểm **1,518,898 quyết định sự kiện** và **107,638 cửa sổ R5**. Cửa sổ chồng lấn có phụ thuộc; FPR chỉ áp dụng cho các cửa sổ có sự kiện đủ điều kiện, không phải toàn bộ thời gian vận hành.

[Kết quả từng run/họ](results-v21/summary.json) · [Hậu kiểm detector](result-audit.json) · [Hậu kiểm dữ liệu/feature](data-audit.json).

## Tự kiểm tra và tái hiện

[README từng bước](README.md) giải thích input/output, cấu hình, theo dõi systemd và cách dừng. [Biên bản khởi chạy](launch.json), [preflight cluster](preflight.json), [đồng hồ/disk các VM](node-preflight.json), [bằng chứng lượt đầu có log](first-capture.json) và [trạng thái được đọc gần nhất](status.json) được giữ riêng.

Cả ba VM báo NTP đã đồng bộ. Khi preflight, đồng hồ VM đi trước Windows quan sát khoảng 143 giây. Timeline/nhãn thực nghiệm dùng giờ VM; không chỉnh đồng hồ giữa lúc thu. Ba VM clone đang có cùng SSH host public key; khóa SSH này không được dùng để suy ra danh tính workload. Danh tính detector dựa trên Pod UID và metadata Kubernetes.

Dự kiến 5–6 giờ thu và hậu kiểm, có thể lâu hơn do xác minh/đóng gói. Chỉ kết luận hoàn tất khi trạng thái và các gate thật sự đạt, không dựa vào thời gian đã chờ. Nếu một lượt lỗi, giữ dữ liệu và dừng; không tự chạy bù để làm đẹp kết quả.

## Tải toàn bộ bằng chứng

[GitHub Release chứa raw archive và dataset chuẩn hóa](https://github.com/SonProCode/kernel-notes/releases/tag/gd5-holdout-v1-20261203). Gói có SHA-256 `d59024577ff22a12dff2a1f755fa3ba23817da7028e96806bebf321d7d86a962`. [Manifest phát hành](release.json) ghi kích thước và checksum do GitHub xác nhận.
