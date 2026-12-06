# Nhật ký triển khai GĐ6

## Phạm vi được phép thực hiện

Theo yêu cầu triển khai GĐ6, làm trên ba VM lab của đề tài. Control plane `192.168.141.142`, worker `.143` và `.144`. Quản trị bằng SSH/sudo; không đưa mật khẩu, token join hay kubeconfig vào repository. Không đổi CNI, không cài mesh toàn namespace, không xóa ứng dụng hay dữ liệu GĐ4/GĐ5.

## Đã làm theo thứ tự

1. Đọc lại đề cương: GĐ6 là triển khai mitigation và tự động chặn/cô lập trong một số kịch bản; GĐ7 mới đo so sánh đầy đủ. Kiểm 196 file baseline GĐ5 giữ đúng SHA-256.
2. Chạy preflight đọc node/Pod/ServiceAccount/policy/tài nguyên; dry-run manifest L4 bằng API. Giữ các báo cáo này như bằng chứng lịch sử trước thay đổi.
3. Tạo adapter live S2, dùng đúng core v2.1/model đã khóa. Lấy UID/SA từ Kubernetes API, ánh xạ đích qua Service và EndpointSlice. Loại dữ liệu trễ/thiếu danh tính, giới hạn một nguồn opt-in, có owner/UID/lease/rollback.
4. Dùng canary L4 đo riêng kết nối mới và channel gRPC cũ. Phát hiện channel cũ vẫn gọi thành công; giữ giới hạn này trong báo cáo.
5. Chạy NP v1, giữ lượt lỗi transport ở watch-only. Đăng ký v2 trước khi chạy lại đủ chín ca mới. Kết quả v2 đạt, đóng gói và kiểm hash khi tải về Windows. Auditor độc lập chấm lại 542 cảnh báo từ native raw.
6. Kiểm các chốt bảo vệ ngoài cohort chính. Sửa assertion opt-out (abstain lần đầu, observe sau đó), timeout chờ grace period và độ chính xác systemd timer. Giữ hai lượt smoke lỗi. Bản guard mới kiểm **hàm quarantine thực** với lease 5 giây, expiry 6,405 giây; thử UID cũ, xóa sai UID và CLI watch-only đều đạt. NP v3 là source hiện hành sau sửa timer/health native sidecar; kết quả chín ca vẫn ghi đúng v2.
7. Tải Istio **1.32.1 Linux amd64** từ release chính thức, kiểm SHA-256 distribution và binary. Cài profile minimal, đặt istiod ở w2, một replica, không gateway. Requests/limits nằm trong `manifests/istio-minimal.yaml`.
8. Snapshot chính xác template của Deployment payment và checkout trước khi thêm injection label. Lần setup đầu dừng do health check chỉ nhìn container thông thường, trong khi Istio dùng native sidecar. Template payment đã rollback về bản cũ; istiod giữ lại để kiểm tra. Sửa kiểm tra để tính cả `initContainerStatuses` có `restartPolicy: Always`; resume theo snapshot đã kiểm UID/template, không purge CRD. Lần setup sau đạt.
9. Nhánh mesh dùng PeerAuthentication STRICT ở payment, sau đó canary AuthorizationPolicy trên `POST /hipstershop.PaymentService/Charge`. Thử caller có mTLS đúng nhưng SA sai, SA checkout đúng dù label khác checkout, plaintext và mua hàng qua frontend. Policy được bật theo lịch; chỉ nhánh NP được gọi là detector-triggered automatic response.
10. Mesh v1 không qua hồi phục cố định ba giây: một RPC vẫn bị deny rồi hai RPC OK. Giữ nguyên archive lỗi, đăng ký v2 trước acquisition mới với hội tụ tối đa 30 giây, ba OK liên tiếp và ba RPC kiểm thêm. Log gRPC bị RBAC deny vẫn có HTTP 200, nên chấm đúng gRPC status/chi tiết RBAC. Không sửa model, không lấy vòng v1 làm vòng v2.
11. V2 qua ba vòng nhưng chưa qua bước guard cuối lượt: một RPC thành công rồi hai deny. Giữ nguyên lượt lỗi và đăng ký acquisition v3 với gate kích hoạt bằng probe thật. Kiểm connection ID cho thấy TCP phía Envoy có thay đổi; chỉ khẳng định client giữ đối tượng gRPC channel, không khẳng định chặn trên cùng TCP cũ. Ghi lại RPC còn lọt khi cấu hình hội tụ.

## Các đường dẫn để double-check

- Code đang chạy: `mitigation/live_s2.py`, `gd6_common.py`, `controller.py`.
- Đo NP: `run_s2.py`; NP protocol v2 là lịch sử đo, v3 dùng source mới để tái hiện.
- Cài mesh: `setup_mesh.py`; canary: `run_mesh.py`; actuator/rollback: `mesh_policy.py`, `rollback_mesh.py`.
- Wrapper nhân chứng: `launch_pilot.py`; không dùng witness/receipts làm input detector.
- Hậu kiểm: `audit_s2.py`, `audit_mesh.py`, `audit_guards.py`.
- Kết quả/giới hạn: [RESULTS.md](RESULTS.md); hướng dẫn lệnh: [RUNBOOK.md](RUNBOOK.md).
- Logs đầy đủ được phân phối qua GitHub Release; báo cáo nhẹ và code trong Git, không đưa raw bundle lớn vào Pages.

## Giải thích native sidecar

Một init container thông thường chạy xong rồi dừng trước ứng dụng. Native sidecar là init container có `restartPolicy: Always`: nó tiếp tục chạy cùng ứng dụng. Vì vậy `kubectl get pods` có thể báo `2/2`, nhưng `status.containerStatuses` chỉ có container ứng dụng; proxy nằm ở `status.initContainerStatuses`. Health check hiện hành tính readiness/restart của cả proxy kiểu này, bỏ qua init thường đã hoàn tất.

## Không diễn giải quá bằng chứng

Một lần gọi thành công trước khi phản ứng là blast radius còn lọt, phải báo. ACK từ Kubernetes không phải mốc datapath đã chặn. Lỗi kết nối mới khi NP bật khác với `PERMISSION_DENIED` từ API authorization. Source identity mTLS chứng minh SA của peer; nó không tự bảo đảm mã ứng dụng trong SA được phép chưa bị compromise. Tải cao ở Pod nạn nhân không đủ căn cứ để cô lập chính Pod đó.

Những lượt smoke lỗi không có snapshot toàn bộ source độc lập ngay lúc bắt đầu; chúng được giữ làm lịch sử lỗi, không đưa vào mẫu tính hiệu quả. Báo cáo guard ghi rõ giới hạn kiểm lại các phản hồi từ chối UID. Tái hiện phát hiện offline GĐ5 và pilot live GĐ6 dùng các artifact riêng.
