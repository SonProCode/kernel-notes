# Bắt đầu phiên mới — đề tài eBPF / Zero Trust

Chốt bối cảnh 07/12/2026. Bản đầy đủ: [BAN_GIAO_GD1_GD6.md](BAN_GIAO_GD1_GD6.md).

## Copy đoạn này vào phiên mới

```text
Tôi tiếp tục đề tài thạc sĩ:
“Phát hiện và giảm thiểu tấn công di chuyển ngang trong hệ thống microservices
phân tán dựa trên eBPF telemetry và chính sách Zero-Trust”.

Workspace: D:\DoAnThacSi
Repo: D:\DoAnThacSi\kernel-notes
GitHub: https://github.com/SonProCode/kernel-notes (main)
Website: https://sonprocode.github.io/kernel-notes/

Hãy đọc trước:
1. D:\DoAnThacSi\kernel-notes\BAN_GIAO_GD1_GD6.md
2. D:\DoAnThacSi\kernel-notes\Testbed_Online_Boutique\mitigation\RECHECK-RESULTS.md
3. ...\mitigation\recheck-20261206\review-summary.json
4. ...\mitigation\recheck-20261206\cluster-final.json
5. ...\detection\holdout-20261203\RESULTS.md và frozen.json

Đã làm GĐ1–GĐ6. Chưa chạy chiến dịch GĐ7.
Lab: K3s 1 server + 2 worker, mỗi VM 4 vCPU/4 GB RAM/đĩa 40 GB.
CP .142, w1 .143, w2 .144 trên subnet 192.168.141.0/24; user sonth32.
CP OS hostname manager, Kubernetes node-name lab-cp; worker là lab-w1/lab-w2.
Thư mục CP: /home/sonth32/Testbed_Online_Boutique.

Boutique v0.10.7, Tetragon 1.8.0, Prometheus/Grafana đã chạy.
Detector GĐ5 đóng băng v2.1 + R5-max-x1; 196 file phải giữ hash.
Holdout 24 case mới có TP ở 15/15 attack runs, không phải 100% event recall.
R5 recall 61,34%, FP=0 trên 92.582 normal windows được gán nhãn; unknown giữ riêng.

GĐ6 mới nhất nghiệm thu NP v4 (9/9 ca) + API v5 (3/3 vòng).
Có 19 kiểm tra mã, 3 negative fixtures của auditor, guard/SIGKILL/TTL,
rollback thực tế và tái dựng mesh; kết quả đều có bằng chứng.
Live auto chỉ cho rule S2 và Pod nguồn opt-in; R5/ancestry vẫn offline.
API policy là canary theo lịch, không phải AuthorizationPolicy tự sinh từ detector.
Giữ đầy đủ API v4 lỗi và mọi RPC chuyển tiếp; không sửa kết quả cũ.

Trạng thái cuối: 3 node Ready, 11 app Pods khỏe, 2 Tetragon agents khỏe,
istiod Ready; checkout/payment có sidecar, payment giữ STRICT + ALLOW
cho SA boutique/checkoutservice gọi Charge:50051.
Loadgenerator=0; không còn Pod thử hoặc NP cô lập tạm; auto responder không chạy vô hạn.
Ngày mai phải kiểm lại trạng thái thực trước khi thay đổi vì đây là snapshot.

Lúc này chỉ đọc và xác nhận bối cảnh/điểm dừng. Chưa chạy lại script cài/đo,
chưa sửa model/ngưỡng, chưa tự apply overlay/rollback guard hoặc triển khai GĐ7.
Sau khi đọc, tóm tắt ngắn những gì đã nắm và phần cần thống nhất tiếp theo.
Giải thích bằng tiếng Việt, dễ hiểu, có ví dụ; ghi chú vào MD và cập nhật repo/web
khi thực hiện công việc mới. Mật khẩu/token/kubeconfig dùng qua kênh riêng.
```

## Chỉ có thể gửi URL thay vì đường dẫn local?

Gửi [bản bàn giao trên GitHub](https://github.com/SonProCode/kernel-notes/blob/main/BAN_GIAO_GD1_GD6.md) hoặc [trang bàn giao trên website](https://sonprocode.github.io/kernel-notes/33-ban-giao-gd1-gd6.html).

Bằng chứng mới nhất: [GitHub Release hậu kiểm](https://github.com/SonProCode/kernel-notes/releases/tag/gd6-strict-recheck-20261207). Không cần tải lại raw hàng trăm MB chỉ để nắm bối cảnh; trước hết đọc báo cáo/manifest nhẹ.
