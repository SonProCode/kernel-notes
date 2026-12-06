# Hậu kiểm và chạy lại GĐ6 ngày 06/12/2026

Yêu cầu: kiểm kỹ và thực thi lại GĐ6 trước khi chuyển giai đoạn. Giữ mọi lượt cũ, không sửa mô hình/ngưỡng hoặc biến các lỗi cũ thành kết quả đạt.

## Những điểm phát hiện khi đọc lại code

- Runner trước ghi completed sau khi gửi lệnh xóa; Pod có thể vẫn Terminating. Bản v4 chờ xóa tự nhiên, chụp cleanup witness rồi mới hoàn tất; hết hạn phải fail.
- Sức khỏe baseline phải yêu cầu đủ container ứng dụng/native sidecar, không được coi baseline tự so với chính nó là đủ nếu vốn đã unready.
- Kiểm lại mất/trễ telemetry ngay trước mutation. Nếu lỗi xảy ra trong lúc API create đang diễn ra, rollback đúng UID sau ACK; không nhận action đó là thành công.
- Ghi lease/đăng ký timer thất bại phải hoàn tác policy vừa tạo. Partial collector startup phải đóng được mà không che lỗi ban đầu.
- Cleanup Pod dùng UID precondition; dừng các tiến trình probe còn chạy khi lỗi. Ghi JSON bằng replace nguyên tử để người đọc không nhận nửa file.

## Protocol mới, trước acquisition

1. Đã rollback **thực tế** guard và hai template theo snapshot, không chỉ check-only. Lưu `actual-rollback.json`.
2. Unit/fault injection: 9 guard + 10 runtime safety checks trên lab-cp, mọi API của nhóm này được mock. Có một lỗi fixture của test ban đầu (thiếu trường name); giữ log, sửa fixture, kết quả 19/19 đạt.
3. NP **v4**, toàn bộ chín ca mới: collector/watch/auto × ba vòng, lịch worker và traffic như v2/v3. Model không đổi. Istiod control plane được giữ nhưng application không có sidecar; không gọi đây là baseline hiệu năng không Istio.
4. Chạy lại real-API guards; kiểm riêng tiến trình tạo quarantine bị SIGKILL trước expiry, timer 5 giây độc lập vẫn xóa đúng UID.
5. Dựng lại hai sidecar từ successful setup snapshot đã rollback, kiểm template/UID/version. Không xóa CRD/control plane.
6. Mesh **v4**, ba vòng mới; giữ mọi lỗi hội tụ, positive controls vẫn phải 100% thành công. Thêm kiểm **SA checkout đúng nhưng RPC path ngoài allowlist**: không policy nhận UNIMPLEMENTED từ server, có policy phải PERMISSION_DENIED từ RBAC. Không tính đây là API nghiệp vụ hợp lệ bị lỗi.
7. Kiểm guard cuối lượt, cleanup, node/agent/ứng dụng, và rollback check-only của deployment mới. Hậu kiểm độc lập native event/UID/policy/receipts/proxy logs, checksum baseline GĐ5.
8. Tài liệu, GitHub Release mới và website cùng ghi rõ kết quả mới, lỗi nếu có và phạm vi kiểm. Không hứa hệ thống không thể có lỗi ở mọi tình huống; chỉ nghiệm thu các kiểm tra đã chạy và bằng chứng tương ứng.

## Điều kiện đạt

Chín ca NP và ba vòng mesh đủ, positive controls không lỗi, nguồn bị chặn đúng phạm vi đã đăng ký, rollback/expiry/cleanup đạt, không restart/change UID ứng dụng trong từng cohort, không leftover probe/policy tạm, ba node và hai agent khỏe. Deny đúng policy và RPC lọt trong hội tụ được báo riêng với lỗi script/availability. Không sửa tiêu chí khi một lượt thất bại.
