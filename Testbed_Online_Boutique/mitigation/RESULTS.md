# Kết quả GĐ6: pilot S2

## NetworkPolicy: đã thực thi và hậu kiểm

Run `gd6-s2-20261204T055544Z-2191921`, protocol `gd6-s2-np-pilot-v2-20261204`. **Chín ca đủ, cleanup không lỗi, auditor độc lập đạt.** Ba vòng dùng thứ tự observe/watch/auto thay đổi, mỗi ca tạo nguồn mới. Vòng 1/3 ở w1, vòng 2 ở w2. Locust gốc 10 users chạy nền, warm-up toàn lượt 120 giây; RPC mới mỗi lần, deadline 3 giây, chu kỳ tối thiểu 2 giây. Đây là pilot, chưa phải benchmark cuối GĐ7.

| Chế độ | Số ca | RPC nguồn thử thành công | RPC nguồn thử thất bại | RPC danh tính hợp lệ thành công | Checkout thật thành công |
| --- | ---: | ---: | ---: | ---: | ---: |
| Observe: collector/parser | 3 | 90/90 | 0/90 | 90/90 | 54/54 |
| Watch: có rule, không action | 3 | 90/90 | 0/90 | 90/90 | 54/54 |
| Auto: rule → cô lập nguồn | 3 | 3/90 | 87/90 | 90/90 | 54/54 |

Mỗi lượt auto có **một RPC lọt trước phản ứng**, sau đó 29 RPC thất bại. Sau API acknowledgement + 3 giây, mọi lần thử còn lại đều thất bại. Ba policy tự động được chứng kiến thực sự ADDED rồi DELETED trên API. Tất cả 27 RPC hồi phục của chín ca thành công sau rollback. Tổng positive control trong chín ca: 270 RPC hợp lệ và 162 checkout thành công.

Auditor đối chiếu **542 quyết định** với dòng Tetragon gốc qua SHA-256, UID, timestamp, tiến trình và socket; chấm lại rule danh tính bằng implementation tham chiếu độc lập. Địa chỉ gốc dạng IPv4-mapped IPv6 `::ffff:10.43.35.94` được chuẩn hóa theo ngữ nghĩa địa chỉ trước khi đối chiếu Service. Không sửa raw data. Mô hình/ngưỡng v2.1 giữ nguyên; 196 file baseline GĐ5 được kiểm hash không đổi.

### Thời gian phản ứng quan sát được

| Ca | Quyết định → API ACK, cùng clock CP | Event → quyết định, wall-clock giữa node | RPC lỗi đầu hoàn tất sau ACK |
| --- | ---: | ---: | ---: |
| r1-auto | 461,0 ms | khoảng 1.151,4 ms | khoảng 393,8 ms |
| r2-auto | 460,0 ms | khoảng 623,9 ms | khoảng 920,5 ms |
| r3-auto | 430,4 ms | khoảng 151,6 ms | khoảng 1.422,5 ms |

Cột API ACK cho biết API đã nhận policy. Nó chưa phải thời điểm datapath chắc chắn có hiệu lực. Các cột wall-clock giữa máy là xấp xỉ; phép bracket SSH đã ghi trong `clock-calibration-pilot.json`, không đổi giờ VM. RPC lỗi hoàn tất bao gồm lịch probe, thời gian kết nối và deadline. Không dùng ba số này thay kết luận latency/overhead thống kê của GĐ7.

P95 HTTP checkout trong từng ca là số mô tả trên 18 mẫu, dao động khoảng 89–308 ms. Nguồn CPU/RAM tại thời điểm đo và CPU/RSS supervisor nằm trong archive; chưa tách thành phần overhead bằng cohort hiệu năng chuyên biệt. Không coi collector-only là hệ thống không telemetry.

### L4 không thu hồi được channel cũ trong canary này

Thử ingress payment chỉ cho label checkout cùng namespace: năm lần kết nối mới của nguồn thử và ba lần của probe cùng SA checkout nhưng khác label đều bị chặn; ba checkout thật vẫn thành công. Sau rollback ba lần gọi nguồn thử thành công.

**27/27 RPC bắt đầu sau khi thêm policy trên channel gRPC mở sẵn vẫn thành công.** Kết quả này giới hạn tuyên bố của nhánh NP vào kết nối mới. Nó cũng chứng minh selector L4 theo label khác với danh tính ServiceAccount. Vì thế GĐ6 có nhánh Istio riêng để kiểm quyền mỗi API request bằng danh tính mTLS.

### Lượt lỗi được giữ lại

NP v1: watch-only gặp bốn timeout ở cả nguồn thử và probe hợp lệ, không có action; một hành trình mua hàng thành công nhưng chậm 8,49 giây. Lượt này không đạt. Bản v2 đổi timeout/pacing về cấu hình GD4 S2 gốc (3 giây/2 giây), chạy lại đủ chín ca mới, không mang ca tốt từ v1 sang. [Báo cáo lỗi v1](PILOT-V1-FAILURE.md).

Smoke guard lần đầu (`gd6-guards-1796365176456176235`) dừng vì assertion yêu cầu mọi dòng opt-out đều ghi `abstain_outside_optin_scope`. Core chỉ ghi quyết định abstain lần đầu cho UID đó, các event tiếp theo ghi `observe`: log có một abstain và 23 observe, không có policy và năm RPC đều thành công. Cleanup chờ Pod bằng timeout 30 giây chạm giới hạn grace period. Bộ thử được sửa để kiểm một abstain đầu, các dòng sau chỉ observe cùng UID và không lease/action; xóa có UID precondition và thời gian chờ phù hợp. Giữ nguyên lượt lỗi, chạy mới phần kiểm guard.

Smoke guard thứ hai (`gd6-guards-1796564991257616460`) qua opt-out và kiểm UID nhưng chạm deadline 25 giây khi đợi timer lease 5 giây. `systemctl show` xác nhận `AccuracyUSec=1min`: timer mặc định có thể gom lịch. Cuối lượt đã dọn policy; journal timer được giữ. Bản hiện hành đặt `AccuracySec=1s`, `RandomizedDelaySec=0` cho cả NP và mesh lease. Kết quả NP v2 không được sửa thành v3: v2 kiểm rollback chủ động; expiry chính xác của bản mới được thử riêng bằng chính hàm quarantine. Hệ điều hành vẫn không cam kết real-time cứng.

## Kiểm bảo vệ và expiry của bản hiện hành

Run `gd6-guards-1796565167340918731` đã đạt. Có 25 cảnh báo native của nguồn opt-out, năm RPC vẫn thành công và không có lệnh cô lập từ những cảnh báo này. Khi tái tạo Pod cùng tên, UID mới khác UID cũ; thử cô lập theo snapshot cũ bị từ chối. API từ chối xóa policy với UID sai. Sau đó **chính hàm quarantine** tạo policy cho Pod thử rảnh với lease 5 giây; reaper độc lập xóa đúng UID sau **6,405 giây** tính từ ACK. Auditor kiểm biên nhận, hash raw, UID lease/reaper và thời gian. Kết quả từ chối stale UID/wrong-delete dựa vào thực thi runner; chưa có toàn bộ Kubernetes audit log để tái dựng độc lập hai phản hồi đó.

CLI controller cũng đã chạy riêng ở watch-only trong 30 giây và kết thúc sạch (`gd6-live-c16a2b3a164649eba97b7d63c5dcc474`). Đây là thử vòng đời CLI; không dùng nó để tính detection recall.

[Báo cáo guard](results-guards.json) · [Auditor guard](audit_guards.py).

## Phạm vi nghiệm thu

Phản ứng tự động live chỉ nối rule S2 về ServiceAccount caller với cô lập một Pod độc lập đã opt-in. Toàn bộ rule ancestry và R5 vẫn offline. Không tự cô lập frontend vì cửa sổ tải cao, không gọi mọi cảnh báo là nguồn tấn công, không tuyên bố chặn đủ S1–S5. Điều kiện GĐ6 trong đề cương là chặn/cô lập tự động **trong một số kịch bản**; benchmark toàn diện thuộc GĐ7.

[Báo cáo máy đọc NP](results-np-v2.json) · [Hướng dẫn từng lệnh](RUNBOOK.md) · [Auditor NP](audit_s2.py).
