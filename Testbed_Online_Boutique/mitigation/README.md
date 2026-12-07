# GĐ6: từ phát hiện tới chặn và cô lập

**Hậu kiểm ngày 07/12/2026 đã đạt: NP v4 đủ 9/9 ca, API v5 đủ 3/3 vòng, 19 kiểm tra mã, 3 negative fixtures cho auditor, guard/SIGKILL/TTL và rollback thực tế.** Đã sửa lỗi ở đường thất bại/cleanup và giả định hội tụ giữa các caller; giữ nguyên lượt API v4 lỗi, không sửa model GĐ5. [Báo cáo kiểm lại và từng lỗi đã sửa](RECHECK-RESULTS.md) · [Bản tổng hợp máy đọc](recheck-20261206/review-summary.json) · [Lab hiện tại](recheck-20261206/cluster-final.json).

Cập nhật 06/12/2026. **GĐ6 đã triển khai và kiểm chứng pilot S2:** NetworkPolicy đủ chín ca; mTLS/phân quyền API đủ ba vòng mới; guard/TTL và hậu kiểm độc lập đạt. Ba lượt auto NP chặn 87/90 RPC nguồn thử, giữ 270/270 RPC hợp lệ và 162/162 checkout thành công. Mesh giữ 90/90 RPC hợp lệ, 15/15 checkout trong ba vòng và năm checkout kiểm thêm khi giữ guard. Có RPC còn lọt trong lúc policy hội tụ; xem báo cáo để hiểu đúng phạm vi.

[Kết quả và giới hạn](RESULTS.md) · [Hướng dẫn từng bước cho người mới](RUNBOOK.md) · [Báo cáo máy đọc](results-np-v2.json).

[Trạng thái lab sau triển khai](cluster-final.json) · [Hậu kiểm mesh](results-mesh-v3.json) · [Nhật ký từng bước](IMPLEMENTATION-NOTES.md) · [Tải toàn bộ bằng chứng](https://github.com/SonProCode/kernel-notes/releases/tag/gd6-s2-pilot-v1-20261206).

![Hai nhánh GĐ6: tự động cô lập bằng NetworkPolicy và canary phân quyền API bằng Istio](https://sonprocode.github.io/kernel-notes/assets/gd6-flow.svg)

## 1. Vì sao chốt GĐ5?

Đề cương ghi GĐ5 (tuần 15–18): xây rule-based detection và đặc trưng anomaly detection, sản phẩm là module phát hiện cùng kết quả ban đầu. GĐ6 (tuần 19–22) mới triển khai mitigation bằng NetworkPolicy/Istio AuthorizationPolicy và chặn/cô lập tự động trong một số kịch bản.

Baseline v2.1, code/model/ngưỡng và kết quả được giữ nguyên. Đợt mới đã đủ 24/24 case, sáu cặp đối chứng, hậu kiểm dữ liệu/feature và hậu kiểm từng quyết định đều đạt. Có TP ở 15/15 run attack khi kết hợp high OR R5. R5 đạt recall 61,34%, FP=0 trên 92.582 cửa sổ normal đã gán nhãn; 14.267 cửa sổ unknown và 488 cảnh báo trên unknown vẫn để riêng.

Đây là đạt checkpoint GĐ5, không phải phát hiện được mọi sự kiện. High theo sự kiện chỉ tìm 159/5.627 sự kiện attack; S4/S5 dựa vào nhánh thống kê. GĐ5 đang có phân tích offline, chưa phải controller live hoặc cơ chế chặn. Những giới hạn đó trở thành yêu cầu thiết kế GĐ6, không phải lý do lặp lại vô hạn trên cohort đã biết.

[Kết quả mới và chứng chỉ hậu kiểm](../detection/holdout-20261203/RESULTS.md) · [Manifest baseline đóng băng](../detection/holdout-20261203/frozen.json) · [Đề cương gốc](../../de_tai_ebpf_zero_trust_microservices%20(1).docx).

## 2. Input và output

Input: cluster Boutique/Tetragon hiện có, baseline v2.1 đã khóa, ma trận quyền và workload/actor đã tái lập được. Output: một đường phản ứng tự động có giới hạn, policy có thể rollback, log quyết định → thực thi → kiểm chứng, và số đo hiệu quả chặn/ảnh hưởng người dùng.

Ví dụ đích đầu tiên: actor ngoài quyền gọi paymentservice thì bị chặn hoặc cô lập; checkoutservice hợp lệ vẫn thanh toán được. Lưu bằng chứng trước khi bật, trong lúc bật và sau rollback. Mỗi điều kiện phải có đối chứng với cùng traffic và cấu hình.

## 3. Thứ tự triển khai

| Bước | Công việc | Sản phẩm/điều kiện qua bước |
| --- | --- | --- |
| 0. Preflight | Đọc node, Pod, ServiceAccount, policy hiện có và tài nguyên | Lab sẵn sàng; chưa coi là đã kiểm chứng enforcement |
| 1. Pilot L4 trên S2 | Đã đo allow/deny, giới hạn ingress payment về checkout | Kết nối mới trái quyền bị chặn; checkout thật và rollback đạt; channel cũ vẫn gọi được |
| 2. Danh tính/phương thức API | Istio 1.32.1 minimal, chỉ inject checkout/payment; đã đo ba vòng mesh v3 | Đúng caller gọi Charge thành công; caller sai nhận PermissionDenied, có peer SAN/TLS và RBAC log; hội tụ kích hoạt/rollback được ghi đầy đủ |
| 3. Phản ứng tự động S2 | Đã chạy collector/watch/auto × ba vòng bằng rule core đã khóa | Đã kiểm event → quyết định → policy → client lỗi → rollback; giữ lượt v1 lỗi |
| 4. Mở rộng có kiểm soát | Hướng mở rộng sau checkpoint S2: xem S5 egress theo allowlist, cân nhắc S1/S4 theo nguồn gây hành vi | Chưa tự động hóa các nhánh này; không biến mọi cửa sổ vượt ngưỡng thành lệnh cô lập |

S2 được ưu tiên vì high tìm đủ 102/102 sự kiện attack có nhãn ở ba lượt mới, và có chính sách caller rõ ràng. Với S4, tín hiệu tăng tải còn có thể xuất hiện ở Pod đang chịu tải; không tự cô lập frontend chỉ vì tốc độ gửi tăng. Notice shell/công cụ mạng cũng không tự kích hoạt chặn.

NetworkPolicy kiểm soát IP/cổng và cần plugin thực thi. Manifest [payment-ingress.candidate.yaml](manifests/payment-ingress.candidate.yaml) chỉ là ứng viên L4 dựa trên label Pod/namespace; các policy cho phép khác có thể cộng thêm quyền. Nó không chứng minh quyền của phương thức Charge hay danh tính mTLS. Với kết nối đã tồn tại, hiệu lực thay đổi policy phụ thuộc implementation, nên phải đo riêng kết nối mới và channel gRPC đang mở. [Nguồn Kubernetes](https://kubernetes.io/docs/concepts/services-networking/network-policies/).

Ở phần Istio, source principal cần mTLS; gRPC dùng POST và đường dẫn đầy đủ dạng `/package.service/method`. Luồng đích của proto lab là `/hipstershop.PaymentService/Charge`. Thử caller đã có mTLS nhưng sai ServiceAccount để chứng minh authorization; báo riêng caller chưa vào mesh bị từ chối ở bước TLS. [Nguồn Istio](https://istio.io/latest/docs/reference/config/security/authorization-policy/).

## 4. Điều kiện nghiệm thu pilot S2

- Có control chưa chặn và intervention có chặn, cùng image/traffic/seed/đích. Khi thêm mesh, có thêm control mesh nhưng chưa bật authorization để tách overhead.
- Nguồn được phép và checkout thật thành công trước/trong/sau. Caller trái quyền bị từ chối theo phạm vi đã chốt; lỗi DNS hoặc service chết không được tính là policy chặn đúng.
- Đo riêng TCP mới, RPC trên channel sẵn có, mã lỗi client và bằng chứng server/proxy. TCP entry hook chỉ chứng minh lần thử, không chứng minh request được nhận hoặc bị chặn.
- Dùng thời điểm event, quyết định, API acknowledgement, hiệu lực thực tế và hồi phục. Chênh lệch offline trước đây không dùng thay latency live.
- Adapter/controller không nhận nhãn, scenario, receipt hoặc tên actor làm đầu vào quyết định. Kiểm Pod UID và namespace còn đúng trước khi tác động; theo dõi dữ liệu trễ/mất/thiếu danh tính.
- Chỉ tác động nguồn vi phạm đã xác định. Ban đầu một Pod mỗi lần, có TTL, log ownership và rollback đúng tài nguyên của run; không xóa Pod hoặc cô lập toàn namespace.
- Đo CPU/RAM, request error/latency người mua, số thao tác/byte còn lọt và thời gian hồi phục; giữ mọi lượt lỗi.
- Không dùng verifier S2 cũ vốn yêu cầu API thành công để chấm lượt mitigation kỳ vọng bị từ chối. Tạo manifest/verifier riêng cho GĐ6.

Protocol pilot v2 và source lúc đo được giữ trong archive. V3 hiện hành chỉ sửa độ chính xác timer sau kiểm thực API; số đo chín ca vẫn ghi đúng là v2. Cohort hiệu năng chính thức cho GĐ7 cần đăng ký riêng. Không sửa cohort GĐ4/GĐ5, không đổi ngưỡng v2.1 để làm đẹp kết quả mitigation.

## 5. Chạy bước chuẩn bị

Trên lab-cp, từ thư mục có `mitigation/`:

```bash
cd ~/Testbed_Online_Boutique
sudo python3 mitigation/00-preflight.py
```

Script chỉ đọc trạng thái Kubernetes và ghi một thư mục `runs/gd6-preflight-...` mới. Nó không cài Istio, không bật loadgenerator và không apply manifest ứng viên. `ready_for_pilot=true` nghĩa là có thể bắt đầu thiết kế/thử pilot; `networkpolicy_enforcement_verified=false` nhắc rằng vẫn phải xác minh đường truyền thực tế.

**Kết quả bước chuẩn bị đã thực hiện:** [preflight](preflight-20261204.json) đạt: ba node Ready, hai agent khỏe, loadgenerator=0; chưa có NetworkPolicy trong boutique và chưa có API security của Istio. RAM quan sát: lab-cp 1.825 MiB, w1 2.387 MiB, w2 1.963 MiB. Đây là số đo lúc kiểm tra, chưa phải cam kết đủ tài nguyên cho mọi cấu hình mesh. [Server-side dry-run](candidate-server-dry-run.json) của manifest L4 được API chấp nhận; policy chưa được lưu và chưa được đo hiệu lực chặn.

Đoạn trên là ảnh chụp **trước pilot**, giữ làm lịch sử. Trạng thái hiện hành đã có istiod, proxy checkout/payment và guard payment; xem `cluster-final.json`. Responder auto được chạy có thời hạn trong thử nghiệm; không để một tiến trình auto chặn vô thời hạn sau đo. Guard API tĩnh được giữ, các policy cô lập tạm đã dọn.
