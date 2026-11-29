# Dataset GĐ5 v1

Trạng thái: prepared. Đầu vào gồm 24 run; 3,085,301 sự kiện. Đây là bộ dữ liệu chuẩn bị, chưa có điểm detector.

- Cohort chính: 24 case khóa theo batch, năm case kế thừa và 19 case mới. Split theo vòng 1/2/3: train/validation/test, mỗi tập tám run; sáu cặp S4/S5 giữ cùng tập.
- Canonical: một dòng cho mỗi normalized row, trỏ về raw_file/raw_line; ground truth ở sidecar riêng. Thứ tự canonical giữ normalized_line, chưa được sắp toàn cục theo thời gian; replay phải sắp timestamp_ns trong từng run/Pod. Bảng window đã được tính bằng dòng thời gian sắp đúng.
- Feature: 25 cột primary; X không gồm metadata/nhãn/receipt. canonical giữ arguments để truy vết, không dùng nguyên canonical làm X. Có thể còn thiên lệch actor/binary/workload dù đã loại tên actor trực tiếp.
- Cửa sổ: T10 W10/S10; R5 W5/S1; R10 W10/S1; R30 W30/S1, đơn vị giây, UTC [t-W,t). Nhãn lịch sử attack khi chứa event attack, nếu không thì unknown khi chứa unknown; còn lại normal. Không đổi unknown hàng loạt.
- Chỉ xuất cửa sổ có sự kiện; chưa chứng minh đầy đủ idle nên không tạo hàng zero. FPR về sau phải nêu phạm vi event-bearing windows. Có bằng chứng health trước/sau và loss counters, không coi đó là chứng minh quan sát hoàn hảo mọi hoạt động.
- common_support chọn đúng giao Pod/mốc chấm điểm giữa bốn cấu hình, sau khi đủ lịch sử 30 giây, trên lưới 10 giây. Nhãn có thể khác vì W khác; không so trực tiếp window recall rồi kết luận tốt hơn. Đánh giá detector cần thêm mức sự kiện/lượt tấn công và độ trễ.
- Baseline là thống kê train-normal, chưa chọn ngưỡng. Không train mô hình hoặc chấm detector trên test. Tóm tắt cohort đã được xem trước nên không gọi test là blind test.
- Hạn chế: ba lượt/kịch bản; rounds w1/w2/w1; actor tạm; không đầy đủ syscall/L7; TCP entry không cho biết thành công; bytes_requested không phải byte đã truyền; file policy giới hạn đường dẫn; không suy rộng sang production.
- Raw-only được giữ riêng với nhãn unknown; nếu khác rỗng, trạng thái cần review và chưa nghiệm thu feature bị ảnh hưởng.
- Artifact QA: reports/quality-report.json, reports/runs/, previews/, feature-catalog.md. Kiểm checksum bằng SHA256SUMS; tái lập bằng pipeline và preparation-protocol.yaml đi kèm provenance.
