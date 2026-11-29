# Tập quản trị hợp lệ đã biết

Một run bổ sung đã được xem trong quá trình phát triển; không thuộc 24 case chính, không làm train/validation/test và không dùng chọn ngưỡng. Mô phỏng operator được phép kiểm tra frontend health endpoint bằng shell/Python. Đây không phải đối chứng bao quát mọi công cụ quản trị, quét cổng hoặc đọc file hợp lệ.

Pilot cũ không có archive-integrity.json lịch sử. Hash member được tính mới trên một staging copy trong bước chuẩn bị, có provenance posthoc-member-checksums.json; không coi là bằng chứng hash tại thời điểm thu. Không thêm/sửa file nào ở run gốc.

Giữ nguyên nhãn lịch sử và khoảng pre_attack/measurement/recovery. Unknown vẫn giữ riêng. R30 có thể có rất ít mẫu vì run ngắn; không nới mép cửa sổ để ép đủ mẫu. Các window ở windows/<config>/auxiliary/, nhãn ở ground-truth/windows/<config>/auxiliary/. Có thể dùng inspect_sample.py với --dataset trỏ tới thư mục này và --label normal/unknown.
