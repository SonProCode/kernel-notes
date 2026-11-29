# Hậu kiểm nhãn và cửa sổ GĐ5

Nhãn gốc được bảo toàn từ normalized v4/v5/v6 của cohort GĐ4 đã hậu kiểm. Đây là kiểm tra giữ nhãn/ghép raw/đếm lại cửa sổ, không phải một lần gán nhãn độc lập mới cho toàn bộ ground truth.

Toàn bộ raw references, loại event, thời gian, Pod UID, binary và exec identity được đối chiếu; toàn bộ hàng window được kiểm đếm tổng normal/attack/unknown, thứ tự ưu tiên nhãn và giới hạn feature.

Lấy tối đa 10 ví dụ cho mỗi run/config/nhãn bằng reservoir sampling seed cố định; ít hơn thì lấy toàn bộ. Bổ sung ví dụ có nhiều phase. Mỗi ví dụ được đếm lại bằng truy vấn sự kiện trong [start,end), độc lập với deque tổng hợp. Không điều chỉnh nhãn hoặc ngưỡng dựa vào các ví dụ test.

| Họ / biến thể / nhãn | Window đã replay độc lập |
| --- | ---: |
| S0/action/normal | 120 |
| S1/action/attack | 96 |
| S1/action/normal | 120 |
| S1/action/unknown | 145 |
| S2/action/attack | 110 |
| S2/action/normal | 120 |
| S2/action/unknown | 142 |
| S3/action/attack | 102 |
| S3/action/normal | 120 |
| S3/action/unknown | 143 |
| S4/action/attack | 120 |
| S4/action/normal | 120 |
| S4/action/unknown | 143 |
| S4/control/normal | 136 |
| S4/control/unknown | 125 |
| S5/action/attack | 111 |
| S5/action/normal | 120 |
| S5/action/unknown | 143 |
| S5/control/normal | 137 |
| S5/control/unknown | 124 |

Các ví dụ, sample_id, khoảng UTC, nhãn hỗn hợp, raw reference đầu/cuối và feature nằm trong previews/<run>.json. Raw references đầu/cuối chỉ là điểm truy vết, không được hiểu là toàn bộ sự kiện trong window. inspect_sample.py có thể đọc lại đầy đủ canonical và nhãn để kiểm một mẫu.

Unknown không chuyển sang normal; không lấy lịch attack làm nhãn cho toàn bộ Pod nền; feature vẫn tính từ tất cả nhãn quan sát. Nhãn lịch sử trượt có thể kéo dài sau hành vi cuối cùng. Không suy window recall từ tỷ lệ operation có log và không suy độ trễ live từ dữ liệu offline.
