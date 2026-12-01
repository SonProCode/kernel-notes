# Kết quả chuẩn bị dữ liệu GĐ5

Ngày 30/11/2026, giờ Việt Nam. **Đã chuẩn bị và kiểm tra bộ chính đủ 24 case.** Đây là nghiệm thu dữ liệu dẫn xuất, chưa phải nghiệm thu detector hoặc kết quả phòng chống tấn công.

## Những gì đã làm

- Chuẩn hóa đủ **3.085.301 sự kiện**; normal 1.274.208, attack 6.038, unknown 1.805.055. Không đổi nhãn lịch sử.
- Khóa registry 24 case, gồm năm lượt kế thừa/19 lượt mới và sáu cặp S4/S5. Chia train/validation/test theo vòng, mỗi tập tám run.
- Bổ sung **2.410.073** giá trị bytes_requested từ raw cho schema cũ; độ phủ byte trên tcp_send sau chuẩn hóa: 3.074.828/3.074.828.
- Tạo canonical/ground truth riêng, 25 feature primary và hai cột cạnh khai báo ở exploratory. Cạnh của nguồn không xác định không bị tự coi là trái phép.
- Kiểm hash archive/member, tất cả raw reference, count/schema/nhãn, policy/mapping/capture health và loss/export counters; kiểm input nguồn không đổi sau xử lý. Raw-only hỗ trợ bị bỏ khỏi normalized: **0**.

## Số hàng đặc trưng thực tế

| Cấu hình | Tổng hàng | normal | attack | unknown | train | validation | test |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| T10 | 11.116 | 9.466 | 89 | 1.561 | 3.700 | 3.713 | 3.703 |
| R5 | 107.758 | 92.648 | 789 | 14.321 | 35.986 | 35.719 | 36.053 |
| R10 | 111.051 | 94.374 | 894 | 15.783 | 37.009 | 37.021 | 37.021 |
| R30 | 105.383 | 84.894 | 1.297 | 19.192 | 35.119 | 35.132 | 35.132 |

Có **10.477** mốc Pod/thời gian chung ở mỗi cấu hình để đối chiếu trên cùng support. Nhãn vẫn có thể khác do lịch sử dài/ngắn khác nhau. Số hàng attack tăng theo W không phải recall cao hơn; một event có thể tham gia nhiều cửa sổ.

Khoảng đánh giá có **1.549.839 sự kiện duy nhất** đủ pha. Các sự kiện setup/warm-up/finalize vẫn ở canonical. Không cộng event_memberships của cửa sổ trượt thành tổng sự kiện duy nhất.

Không tạo window idle toàn 0 khi chưa đủ bằng chứng. Các mốc không có event trong lưới của Pod đã quan sát được có thống kê riêng trong report; không dùng chúng để tăng mẫu normal hoặc mẫu số FPR.

## Bằng chứng kiểm tra

- Kiểm cấu trúc/allowlist/nhãn/đếm trên toàn bộ 335.308 hàng thuộc bốn cấu hình.
- **2.497 window** lấy mẫu bằng seed cố định được replay độc lập bằng cách đếm trực tiếp sự kiện; có **168 ví dụ biên pha**. Định danh và raw reference nằm trong preview.
- 14 kiểm thử cho biên nanosecond, [start,end), không lấy tương lai, unknown, missing/zero, IP-mapped IPv6, IP+cổng, file hook, enrichment và chống đưa nhãn/ID vào feature đã qua.
- Dựng lại riêng case S3 r1 cùng code/config/môi trường: **15/15 file có SHA-256 giống nhau**, gồm canonical, nhãn, feature/exploratory Parquet và preview. Chưa lặp lại toàn bộ 24 case lần hai.
- RAM peak được ghi nhận: **202.07 MiB**, dưới mục tiêu 1 GiB. Tổng thời gian pipeline chính: **1011.5 giây**; không bao gồm nghiên cứu, viết code/tài liệu, đóng gói và upload.

## Một mẫu đọc được

Lệnh inspect_sample với S3 r1/R10/attack đã tự đếm lại một mẫu gồm **9 sự kiện: 4 attack và 5 unknown**, có 5 exec, 2 exit, 1 TCP attempt và 1 TCP send; tổng byte yêu cầu gửi là 85. Feature vẫn dùng cả chín sự kiện, không chỉ lấy bốn dòng attack. Đây là kiểm dữ liệu, không phải một lần detector phát hiện thành công.

## Tập phụ trợ và giới hạn

- Bộ quản trị hợp lệ đã biết gồm 10.435 sự kiện (normal 5.931, unknown 4.504), ngoài cả ba split chính. Có kiểm lại canonical/window và hướng dẫn mở mẫu normal. Không dùng để fit hoặc chọn ngưỡng.
- Pilot quản trị cũ thiếu report hash lúc thu; hash member của tập phụ được tính mới trên staging copy và ghi rõ posthoc. Không thêm bằng chứng ngược vào run gốc.
- Chưa có mô hình, cảnh báo hoặc điểm detector trên test. Baseline chỉ là thống kê train-normal, chưa lựa chọn W/S/ngưỡng.
- File/syscall/L7 không quan sát toàn bộ; actor tạm và số lượt ít; split w1/w2/w1; summary cả cohort đã được xem. Không suy rộng thành khả năng phát hiện mọi tấn công production.

## Tải và double check

[Gói dataset đầy đủ trên GitHub Release](https://github.com/SonProCode/kernel-notes/releases/tag/gd5-data-v1-20261130) có canonical, nhãn, Parquet, preview, báo cáo và checksum cho bộ chính/bộ phụ riêng. [Manifest phát hành và SHA-256](published/release-manifest.json) ghi trạng thái xuất bản thực.

[Báo cáo nghiệm thu máy đọc được](published/acceptance-review.json) · [Quality report](published/gd5-prep-v1/reports/quality-report.json) · [Registry](published/gd5-prep-v1/run-registry.json) · [Danh mục feature](published/gd5-prep-v1/feature-catalog.md).

Dùng hướng dẫn ở README để tải, kiểm hash, validate và inspect một mẫu. Bước tiếp theo là xây luật theo sự kiện và luật thống kê, sau đó mới chọn cấu hình bằng train/validation.


## Hậu kiểm nghiêm ngặt ngày 01/12/2026

**Đạt trong phạm vi chuẩn bị dữ liệu lab, đủ để chuyển sang xây luật phát hiện.** Bộ kiểm tra độc lập không import builder, đọc lại nguồn raw/normalized của toàn bộ 24 case, rồi tính lại các đặc trưng bằng tìm kiếm nhị phân và tổng tích lũy NumPy.

- Đối chiếu lại đủ 3.085.301 sự kiện cùng socket, byte yêu cầu gửi, file/return và nhãn lịch sử; checksum nguồn và artifact khớp.
- Tính lại **8.382.700 giá trị feature** trên **335.308 hàng**, không chỉ lấy mẫu. Cả 25 cột đều khớp.
- Kiểm thời gian nanosecond, khoảng [start,end), lưới W/S, cửa sổ thiếu/thừa/trùng, các nhãn hỗn hợp và giao common_support thực tế giữa bốn cấu hình.
- Tính lại min/median/p95/p99/max và số mẫu baseline chỉ từ normal của train; khớp thống kê đã phát hành. Split/cặp đối chứng khớp batch đã khóa.
- Tập quản trị hợp lệ riêng: tính lại 21.575 giá trị trên 863 hàng, đều khớp; không nhập vào cohort chính hoặc train.
- Chạy lại 14 kiểm thử builder và bốn kiểm thử auditor, **18/18 đạt**; trường hợp cố ý sai số byte, NaN, nhầm null/zero và lệch chiều dài đều bị từ chối.
- Gói GitHub Release vẫn khớp SHA-256 bản cục bộ. Không sửa raw, nhãn hoặc dataset v1; chỉ bổ sung công cụ/báo cáo hậu kiểm.

**Điểm đã bổ sung:** lệnh validate cũ kiểm cấu trúc và đếm cơ bản, chưa kiểm mọi giá trị feature. Vì vậy từ nay dùng thêm strict_audit.py trước khi nghiệm thu dữ liệu cho detector. Hướng dẫn có lệnh tái chạy và dependency riêng; auditor này dùng RAM nhiều hơn pipeline xây v1.

Kết quả này xác nhận tính nhất quán và cách tính feature, không phải gán lại độc lập ý định attack từ đầu hay chứng minh hiệu quả detector. Những giới hạn vẫn giữ: ba lượt/kịch bản trên cùng cluster, actor tạm, nhiều unknown, chưa bao quát L7/toàn bộ syscall/idle và test không phải blind test. Chưa chọn W/S/ngưỡng theo điểm detector.

[Báo cáo toàn bộ 24 case](published/strict-audit.json) · [Hậu kiểm tập quản trị](published/strict-auxiliary-audit.json) · [Kiểm thử](published/strict-tests.json) · [Checksum gói phát hành](published/strict-release-audit.json).
