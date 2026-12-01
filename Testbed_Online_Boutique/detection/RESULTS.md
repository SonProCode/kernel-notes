# Kết quả detector GĐ5 v1

Ngày 01/12/2026. **Đã triển khai và đánh giá baseline offline; chưa hoàn tất mục tiêu phát hiện đủ S1–S5.** Có tín hiệu khớp ground truth ở S1/S3/S4/S5 của các run test; **S2 bị bỏ sót**. Không sửa cấu hình sau khi xem test.

## 1. Cấu hình đã khóa từ validation

Tám run train chỉ dùng học baseline normal. Tám run validation dùng so 24 ứng viên; tám run test chỉ chấm sau khi có locked.json. Tập quản trị hợp lệ được chấm riêng sau khóa, không dùng chọn ngưỡng.

Ứng viên chọn: **R5-max-x1**: lịch sử 5 giây, cập nhật mỗi giây. Cảnh báo nếu ít nhất một feature **lớn hơn** ngưỡng:

| Feature | Ngưỡng |
| --- | ---: |
| tcp_attempt_rate | 1 lần thử/giây |
| tcp_send_rate | 139 sự kiện/giây |
| bytes_requested_rate | 63.756,8 byte yêu cầu/giây |
| distinct_destination_ports | 21 cổng trong lịch sử |

Validation: 161 TP, 103 FN, 0 FP/30.683 normal windows; 96 cảnh báo unknown. Nhánh thống kê có tín hiệu ở ba trong năm run attack validation. Đạt ngân sách FPR validation ≤1% trong phạm vi mẫu có nhãn; không có bảo đảm tương tự cho production.

Ngưỡng là max train-normal, với floor 1 theo protocol, không phải số được dò từ test. [Khóa cấu hình](results/v1/locked.json) · [Đủ 24 ứng viên](results/v1/validation-candidates.json) · [Model và nguồn train](results/v1/fitted.json).

## 2. Kết quả test — giữ nguyên cả phần bỏ sót

| Nhánh | TP | FN | FP | TN | Precision | Recall | Unknown được cảnh báo |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Theo sự kiện | 21 | 1.982 | 0 | 427.474 | 100% | 1,05% | 5 |
| Theo window R5 | 162 | 101 | 0 | 31.035 | 100% | 61,60% | 177 |

**Hai hàng có đơn vị khác nhau, không cộng TP hoặc so recall trực tiếp.** Nhánh sự kiện chỉ bắt một số hành vi runtime; mẫu số attack có cả nhiều TCP send thuộc S4/S5 nên recall toàn bộ event thấp. Không dùng precision 100% trên tập lab nhỏ để quảng bá detector hoàn hảo. Unknown nằm ngoài ma trận nhị phân; 177 cảnh báo window unknown vẫn cần phân tích, chưa được coi là đúng hoặc sai.

### Theo từng run attack của test

| Kịch bản | Event TP / attack events | Window TP / attack windows | Diễn giải |
| --- | ---: | ---: | --- |
| S1 | 0/22 | 12/18 | Tín hiệu thống kê hoạt động mạng |
| S2 | 0/34 | 0/63 | Bỏ sót; thiếu ngữ cảnh quyền/danh tính nguồn hoặc L7 để kết luận |
| S3 | 21/39 | 0/24 | Bắt một phần exec shell/công cụ, binary mới và file permission |
| S4 | 0/1.728 | 94/94 | Tăng hoạt động mạng; có thêm 177 cảnh báo unknown trong run này |
| S5 | 0/180 | 56/64 | Vượt thống kê gửi; không chứng minh dữ liệu gửi là bí mật |

Hai nhánh bổ trợ nhau có ít nhất một cảnh báo khớp nhãn trong **4/5 run attack của test**. Đây là mô tả theo năm run, không phải “recall 80% trên mọi tấn công”, và không phải một ma trận confusion hợp nhất giữa event/window. Chưa phát hiện mọi operation của các run đã khớp.

Window khớp đầu tiên cách sự kiện attack đầu tiên khoảng 3,043 giây ở S1, 0,920 giây ở S4, 4,837 giây ở S5. S3 có event khớp tại mốc sự kiện attack đầu tiên. Đây là **offset theo timestamp của dữ liệu offline**, không phải độ trễ hệ thống live bằng 0 hay dưới một giây.

[Kết quả event theo run/rule](results/v1/test-events.json) · [Kết quả window theo run](results/v1/test-windows.json).

## 3. Đối chứng và báo nhầm

Các phần có nhãn normal trong S0 nghiệp vụ và các cặp đối chứng S4/S5 của test có 0 cảnh báo. Tuy nhiên:

- Tập quản trị hợp lệ đã biết có **1 FP của nhánh sự kiện trên 5.931 normal events**; FPR event khoảng 0,0169%. Một sự kiện quản trị hợp lệ vẫn có thể bị coi là bất thường. Không mở rộng baseline bằng mẫu này sau khi xem kết quả.
- Nhánh window có 0 FP trên 379 normal windows của tập quản trị; 16 window unknown vẫn tách riêng.
- FPR event dùng mẫu số có rất nhiều tcp_send; không đồng nghĩa tỷ lệ báo nhầm trên các lần operator thao tác là 0,0169%.
- Metadata mạng không đủ để phân biệt ý định truyền hợp lệ với lấy cắp dữ liệu trong mọi trường hợp. Tín hiệu S5 hiện tại là vượt baseline, có thể phụ thuộc timing/burst của workload lab; chưa được gọi là nhận diện nội dung exfiltration.

[Đối chứng quản trị — event](results/v1/auxiliary-events.json) · [Đối chứng quản trị — window](results/v1/auxiliary-windows.json).

## 4. Kiểm tra độc lập

- Bảy unit test qua: loại metadata đáp án khỏi rule, nguồn role chưa biết phải abstain, binary mới, missing/ngưỡng bằng nhau, unknown không thành normal, mẫu số rỗng không thành 100% và file rule cần path.
- Replay alert đã lưu, ghép lại ground truth riêng để tự đếm TP/FP/TN/FN/unknown của test và quản trị, không gọi hàm score của detector.
- Tính lại quyết định từng test window trực tiếp từ bốn ngưỡng trong khóa; sample_id cảnh báo và chỉ số đều khớp.
- Hash code, fitted model và khóa test khớp; wrapper kiểm checksum dataset trước mỗi pha. Không sửa dữ liệu đã hậu kiểm, chưa chặn hoặc đổi cấu hình cluster.

[Report kiểm tra độc lập](results/v1/independent-evaluation-audit.json) · [Manifest đánh giá](results/v1/evaluation-manifest.json) · [Provenance](results/v1/run-provenance.json).

## 5. Những gì cần làm tiếp để nâng chất lượng

1. Bổ sung cách xác định danh tính/quyền gọi cho S2, ví dụ metadata ServiceAccount/identity được kiểm chứng và policy khai báo rõ. Nếu cần biết phương thức API, bổ sung nguồn L7. Không lấy source role trong receipt làm feature.
2. Cải thiện ngữ cảnh của luật runtime để giảm báo nhầm quản trị hợp lệ. Dữ liệu operator hiện đã được xem; những cải tiến dùng nó chỉ là phát triển, không phải blind test.
3. Với S5, cần thêm ngữ cảnh đích được phép và dữ liệu truyền; riêng byte/rate không chứng minh bí mật bị lấy cắp.
4. Nếu thay rule/ngưỡng sau khi đã xem test v1, tạo version mới và công bố việc đã mở test; muốn đánh giá giữ lại thực sự cần bộ mới chưa dùng để phát triển. Không viết đè kết quả v1 rồi tiếp tục gọi là test chưa thấy.

Kết quả v1 là baseline và bằng chứng tái lập để phát triển tiếp, **chưa phải nghiệm thu toàn bộ detector cho luận văn**. Dataset vẫn là ba lượt mỗi họ trên cùng cluster, actor mô phỏng và độ phủ telemetry giới hạn. Chưa có kết quả enforcement hoặc đánh giá live.
