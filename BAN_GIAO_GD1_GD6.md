# Bàn giao đề tài từ GĐ1 đến GĐ6

**Chốt bối cảnh ngày 07/12/2026. Dành cho người dùng và phiên làm việc mới.**

Đây là bản tổng hợp trạng thái, quyết định, kết quả và đường dẫn bằng chứng. Các lệnh cài đặt/đo trong tài liệu gốc dành cho đúng môi trường và phiên bản; việc đọc bản bàn giao không có nghĩa cần chạy lại chúng.

## 1. Đọc nhanh: hiện đang ở đâu?

- Đã làm GĐ1–GĐ6 theo phạm vi bên dưới. **Chưa triển khai đợt đánh giá tổng thể GĐ7**.
- Đề tài: **Phát hiện và giảm thiểu tấn công di chuyển ngang trong hệ thống microservices phân tán dựa trên eBPF telemetry và chính sách Zero-Trust**.
- Lab thật: ba VM, mỗi VM **4 vCPU, khoảng 4 GB RAM, đĩa ảo 40 GB**; một K3s server và hai agent. K3s là Kubernetes dùng được nhiều node.
- Workload: Online Boutique **v0.10.7**, namespace `boutique`; Prometheus/Grafana ở `monitoring`; Tetragon **1.8.0** ở `telemetry`.
- Detector GĐ5 đóng băng ở **v2.1**, gồm rule theo sự kiện và nhánh thống kê **R5-max-x1**. Đã kiểm trên 24 case thu mới theo thời gian, không tune lại theo dữ liệu mới.
- GĐ6 mới nhất đã kiểm lại nghiêm ngặt: **NP v4 đủ 9/9 ca; API/mesh v5 đủ 3/3 vòng; 19 kiểm tra mã; 3 negative fixtures của auditor; rollback thật; guard và SIGKILL/TTL**.
- Live responder hiện chỉ nối **rule S2 về ServiceAccount caller tới payment** với cô lập một Pod thử đã opt-in. Ancestry/R5 và tự động S1/S3/S4/S5 chưa được nối live.
- Lab cuối lượt: ba node Ready, 11 Pod ứng dụng khỏe, hai agent Tetragon khỏe/không restart, một istiod Ready. Checkout/payment có proxy. Giữ STRICT + ALLOW ở payment. **Loadgenerator=0, không còn Pod thử/NetworkPolicy cô lập tạm; không có responder auto chạy vô thời hạn.**
- Các kết quả có phạm vi cụ thể; không gọi đây là hệ thống hoàn hảo, phát hiện 100% sự kiện hoặc chặn tức thì mọi TCP cũ.

**Điểm đọc đầu tiên cho phiên mới:** [báo cáo hậu kiểm GĐ6](Testbed_Online_Boutique/mitigation/RECHECK-RESULTS.md), [bản tổng hợp máy đọc](Testbed_Online_Boutique/mitigation/recheck-20261206/review-summary.json), [trạng thái lab cuối](Testbed_Online_Boutique/mitigation/recheck-20261206/cluster-final.json).

### Nhìn cả sáu giai đoạn qua đầu vào và đầu ra

| Giai đoạn | Nhận gì? | Làm gì và tạo ra gì? |
| --- | --- | --- |
| GĐ1 | Đề cương, tài liệu R và bài toán | Xác định khái niệm, threat model, phạm vi; tạo học liệu tiếng Việt và thiết kế lab. |
| GĐ2 | Thiết kế và ba VM | Dựng Kubernetes, Boutique, monitoring và tải mua hàng; tạo môi trường chạy ổn định để đo. |
| GĐ3 | Lab có traffic | Gắn Tetragon, policy quan sát và schema; tạo raw telemetry, log chuẩn hóa và baseline. |
| GĐ4 | Lab cùng bộ thu log | Chạy S0–S5, đối chứng và đo lặp; tạo dữ liệu normal/attack/unknown có bằng chứng nhãn. |
| GĐ5 | Dữ liệu GĐ4 | Chuẩn hóa, tách feature/label, chia run, xây detector; tạo model/policy đóng băng, cảnh báo và kết quả holdout. |
| GĐ6 | Detector S2 đã kiểm cùng danh tính nguồn | Nối cảnh báo với cô lập nguồn thử, kiểm API/mTLS riêng; tạo bằng chứng chặn, kiểm dịch vụ hợp lệ và rollback. |

Ví dụ xuyên suốt: một Pod không được phép gọi payment → GĐ3 ghi TCP event → GĐ4 đối chiếu thao tác để gán nhãn → GĐ5 nhận ra caller lệch quyền → GĐ6 dùng nhánh live S2 cô lập đúng Pod opt-in. Không cần huấn luyện lại model mỗi lần gọi API; cũng không tự dùng toàn bộ log đã gán nhãn làm đầu vào live.

## 2. Workspace, repository và nguồn sự thật

| Mục | Vị trí |
| --- | --- |
| Workspace Windows | `D:\DoAnThacSi` |
| Repository chính | `D:\DoAnThacSi\kernel-notes` |
| Thư mục code/lab local | `D:\DoAnThacSi\kernel-notes\Testbed_Online_Boutique` |
| Thư mục làm việc trên VM control plane | `/home/sonth32/Testbed_Online_Boutique` |
| Đề cương người dùng cung cấp | `D:\DoAnThacSi\de_tai_ebpf_zero_trust_microservices (1).docx` |
| Bản đề cương trong repo | [de_tai_ebpf_zero_trust_microservices (1).docx](https://github.com/SonProCode/kernel-notes/blob/main/de_tai_ebpf_zero_trust_microservices%20%281%29.docx) |
| GitHub | [SonProCode/kernel-notes](https://github.com/SonProCode/kernel-notes), nhánh `main` |
| Website | [Kernel Notes](https://sonprocode.github.io/kernel-notes/) |
| Hướng dẫn vào phiên mới | [BAT_DAU_PHIEN_MOI.md](BAT_DAU_PHIEN_MOI.md) |

Checkpoint kết quả trước bản bàn giao là commit `9b2ec2f`; source/report của release hậu kiểm nằm ở commit `2ea4155`. Source chính xác lúc đo còn được giữ trong từng archive/protocol, nên không suy từ HEAD hiện tại rằng mọi run cũ dùng cùng code.

Tài liệu và JSON có ngày là **ảnh chụp lịch sử**. Nếu README ban đầu mô tả “chưa có detector/mesh”, đối chiếu bản hiện hành trước: GĐ5 đọc `detection/V21.md` và holdout; GĐ6 đọc `mitigation/RECHECK-RESULTS.md`. Không sửa số đo cũ để làm chúng trông mới hơn.

## 3. Mục tiêu và threat model đã dùng

Giả định thí nghiệm là attacker **đã có khả năng thực thi trong một Pod lab** và thử đi ngang tới service khác. Actor thường là Pod tạm có giới hạn, không phải bằng chứng đã khai thác một CVE của Online Boutique. Tải phụ, token và payload đều phục vụ mô phỏng trong lab; không thử tấn công dịch vụ bên ngoài.

Luồng mong muốn:

```text
Microservices chạy bình thường / hành vi mô phỏng
    → Tetragon ghi hoạt động kernel và metadata Kubernetes
    → chuẩn hóa + giữ raw reference, tách nhãn khỏi quan sát
    → rule sự kiện / đặc trưng lịch sử + detector thống kê
    → cảnh báo có lý do và danh tính nguồn
    → GĐ6: phản ứng có giới hạn, policy, kiểm hiệu lực và rollback
```

Phân biệt **danh tính**, **quyền** và **hành vi**. mTLS xác thực peer; AuthorizationPolicy quyết định peer được gọi API nào. Rule mạng dựa trên ServiceAccount suy ra từ API là kiểm lệch quyền theo quan sát, chưa tự tạo bằng chứng mật mã. Một Pod dùng đúng SA được phép nhưng bị compromise có thể qua rule caller đó.

Ví dụ chính: ma trận cho `boutique/checkoutservice` gọi payment. Pod SA `default` gọi trực tiếp payment là lệch quyền; checkout thật vẫn phải thanh toán được khi chặn nguồn thử.

## 4. GĐ1 — nền tảng và mô hình bài toán, tuần 1–3

Đã tạo học liệu tiếng Việt có giải thích cho người mới, ví dụ Kubernetes, Zero Trust, lateral movement, eBPF, Falco/Tetragon, dữ liệu và thực nghiệm; sau đó bổ sung Istio, anomaly detection và đánh giá phản ứng.

| Nhóm | Nguồn đề cương | Ý nghĩa đã học |
| --- | --- | --- |
| Bài toán/đe dọa | R1 NIST SP 800-207, R2 MITRE TA0008, R3 OWASP Kubernetes Top Ten | Tài sản cần bảo vệ, trust boundary, least privilege, di chuyển ngang |
| Kubernetes | R6 Concepts/RBAC/ServiceAccount, R7 NetworkPolicy | Pod, Service, namespace, labels, UID, identity, L3/L4 enforcement |
| Workload/quan sát | R8 Online Boutique, R11 eBPF, R14 Falco, R16 Tetragon | Dựng workload, thu process/network/file telemetry |
| Policy/phát hiện | R19 Istio Security, R20 AuthorizationPolicy, R18 so sánh công cụ, R23 GNN, R24 PROCATCH | mTLS/L7, hướng anomaly/graph và phương pháp đánh giá |

Tài liệu: [học liệu tuần 1–2](HocLieu_Tuan1_Tuan2/README.md), [tuần 3](HocLieu_Tuan3/README.md), [nguồn và PDF](TaiLieu_Tuan1_Tuan2/). Thư mục `TaiLieu_Tuan1_Tuan2/PDF/` có bản PDF của nhiều trang docs; đây không phải tất cả đều là bài báo nghiên cứu. R8 có ZIP source v0.10.7. R1 có PDF NIST. R23/R24 là nguồn tham khảo định hướng; **chưa triển khai GNN hoặc một bản PROCATCH đầy đủ**.

### Từ điển ngắn để hiểu các giai đoạn sau

| Khái niệm | Hiểu trong chính lab này |
| --- | --- |
| Pod / container / process | Pod là đơn vị Kubernetes chứa container; trong container có tiến trình Linux. Tetragon quan sát tiến trình/hoạt động kernel rồi gắn lại Pod. |
| Deployment | Khai báo số replica/template; rollout có thể tạo Pod mới và UID mới. |
| Service | IP/DNS ổn định trỏ tới Pod qua selector; không đồng nhất một tiến trình hoặc một kết nối. |
| Namespace | Nhóm tài nguyên, không tự tạo mọi ranh giới mạng mong muốn. |
| ServiceAccount / Pod UID | SA là danh tính workload; UID nhận diện đúng một đời Pod. Pod mới cùng tên không có cùng UID. |
| Zero Trust | Quyền theo danh tính/ngữ cảnh được kiểm; vị trí “ở trong cluster” chưa đủ để được gọi payment. |
| eBPF / Tetragon | Hook kernel và agent tạo telemetry; thêm TracingPolicy để chọn tín hiệu cần quan sát. |
| NetworkPolicy | L3/L4 theo selector/IP/cổng. Phải có enforcement, có tính cộng quyền; không tự hiểu method Charge hay mTLS principal. |
| Envoy / mTLS / AuthorizationPolicy | Proxy cạnh workload; mTLS xác thực hai chiều; policy quyết định peer/method/path nào được đi qua. |
| Feature / label | Feature là quan sát dùng dự đoán; label là đáp án đối chiếu sau dự đoán. Receipt hỗ trợ label nhưng không làm input. |
| Threshold / anomaly | Ngưỡng so lịch sử với baseline đã học; vượt ngưỡng là tín hiệu, chưa đủ kết luận mọi tình huống là attack. |
| p95 / overhead | p95: khoảng 95% mẫu được tính không chậm hơn mốc đó. Overhead: chênh lệch giữa điều kiện được kiểm soát, không phải một snapshot CPU bất kỳ. |
| Rollback / TTL | Hoàn nguyên đúng tài nguyên đã tạo; lease/timer giới hạn thời gian policy tạm, với các phụ thuộc hệ thống đã nêu. |

## 5. GĐ2 — testbed và traffic bình thường, tuần 4–6

### 5.1. Ba máy và phần mềm thực tế

| IP | Hostname OS từng quan sát | Node Kubernetes | Vai trò |
| --- | --- | --- | --- |
| `192.168.141.142` | `manager` | `lab-cp` | K3s server/control plane, có taint dành tài nguyên cho hệ thống |
| `192.168.141.143` | `worker-1` | `lab-w1` | Worker 1 |
| `192.168.141.144` | `worker-2` | `lab-w2` | Worker 2 |

Tài khoản SSH lab là `sonth32`. Mật khẩu/token/kubeconfig không nằm trong bản bàn giao công khai; dùng thông tin truy cập riêng do người dùng quản lý. GitHub đã có cơ chế xác thực Git của máy quản trị; không in credential helper output.

Quan sát thực tế: Ubuntu **22.04.5 LTS**, kernel **5.15.0-198-generic**, K3s **v1.35.9+k3s1**, containerd **2.2.7-k3s1**. Preflight ghi CPU capacity **4** mỗi node, RAM khoảng 3,97 triệu KiB. Tài liệu thiết kế cũ đề xuất Ubuntu 24.04/2 vCPU; **đó là đề xuất, không phải số đo của lab đang dùng**. Đĩa ảo đã được phân bổ/mở rộng theo yêu cầu 40 GB; filesystem/khả dụng nhỏ hơn dung lượng đĩa danh nghĩa.

Đã chuẩn bị mạng riêng, node IP/NIC, MAC/machine-id khi clone, route/DNS/HTTPS, đồng bộ giờ, swap và BTF trước triển khai. K3s dùng Flannel VXLAN, Pod CIDR `10.42.0.0/16`, Service CIDR `10.43.0.0/16`, có controller NetworkPolicy tích hợp. Traefik, ServiceLB, local-storage đã tắt theo cấu hình lab. Một server SQLite không phải HA control plane.

### 5.2. Placement và luồng dịch vụ

- w1: frontend, checkoutservice, cartservice, redis-cart, adservice; loadgenerator nằm w1 khi bật.
- w2: paymentservice, shippingservice, emailservice, currencyservice, productcatalogservice, recommendationservice.
- `nodeSelector` cố định vị trí cho tái hiện. Không suy rằng worker hỏng thì ứng dụng tự chuyển sang worker còn lại.
- 11 Pod nền, 12 khi bật một loadgenerator. Service ứng dụng dùng ClusterIP. Payment gRPC TCP **50051**; đường gọi đầy đủ của Charge là `/hipstershop.PaymentService/Charge`.

Luồng chính: loadgenerator/trình duyệt → frontend → các service phục vụ trang/giỏ/checkout. Checkout phối hợp catalog/currency/cart/shipping/payment/email; cart dùng Redis; recommendation dùng catalog. Đã có sơ đồ PDF trong `Testbed_Online_Boutique/output/pdf/`, gồm sơ đồ service và sơ đồ tổng quan cụm.

### 5.3. Monitoring và cách truy cập

Prometheus/Grafana cài bằng `kube-prometheus-stack` chart **93.3.0**, namespace/release `monitoring`; cấu hình ở `monitoring/values-s0.yaml`. Grafana trên w1, Prometheus trên w2, node-exporter trên node. Prometheus lab giới hạn 1 ngày/1 GB, storage tạm; xuất số liệu cần giữ trước khi tái tạo Pod.

Locust là **loadgenerator gốc của Online Boutique**, không phải service do assistant tự nghĩ ra. Một replica dùng **10 virtual users, spawn RATE=1** và gọi `frontend:80` từ trong cluster. Trình duyệt/SSH tunnel không cần mở để Locust chạy.

Port-forward trên CP thường chỉ nghe loopback, vì vậy truy cập IP CP:8080 trực tiếp không tương đương localhost qua tunnel. Lệnh xem ở mục 12. Prometheus/cAdvisor cho CPU/RAM, trạng thái tài nguyên; request p95 cần Locust/nguồn đo request phù hợp, không lấy `kubectl top` làm latency.

Hướng dẫn: [testbed](Testbed_Online_Boutique/README.md), [monitoring](Testbed_Online_Boutique/monitoring/README.md), [overlay ứng dụng](Testbed_Online_Boutique/boutique/), [cluster config](Testbed_Online_Boutique/cluster/).

## 6. GĐ3 — Tetragon, schema và baseline, tuần 7–10

Chọn **Tetragon 1.8.0** chạy DaemonSet trên hai worker. Falco có học liệu, chưa có kết quả so sánh Falco/Tetragon theo cohort hiệu năng riêng.

Code chính trong `telemetry/`:

- `01-install.sh`: namespace/agent, Prometheus ServiceMonitor, TracingPolicy và dashboard.
- `02-smoke.sh`: kiểm process/network event trên cả hai worker.
- `03-baseline.sh`: bật tải, warm-up/measurement, thu raw/normalized/Locust/snapshot và cleanup.
- `normalize.py`, `analyze.py`, `policy.yaml`, `values-tetragon.yaml`, `dashboard.json`.

Quan sát gồm process exec/exit, `tcp_connect`, `tcp_sendmsg`; file access có policy cụ thể. Theo dõi file là lựa chọn của TracingPolicy, không phải mọi file tự được quan sát. Hook permission không chứng minh nội dung đã được đọc/đánh cắp. Byte tcp_send là **bytes requested**, không phải byte đã tới receiver.

**Đơn vị quan trọng:** một HTTP request có thể tạo nhiều kernel event; một TCP channel có thể phục vụ nhiều RPC; process chạy lâu không tạo process_exec cho từng request. Vì vậy 2.000 request không tương đương 2.000 dòng Tetragon.

Baseline `s0-tetragon-20261116T172527Z-2155454` chỉ có ba sự kiện/capture không đạt: loại khỏi baseline phân tích. Baseline 17/11 `s0-tetragon-20261117T162618Z-3967383` có **141.642 sự kiện**, giữ làm tham chiếu lịch sử; không mặc định là đối chứng khớp của mọi phiên bản attack/policy sau đó.

Nguồn: [GĐ3 README](Testbed_Online_Boutique/telemetry/README.md), [danh mục run](Testbed_Online_Boutique/runs/README.md).

## 7. GĐ4 — S0–S5, nhãn và đo lặp, tuần 11–14

| Họ | Nội dung thực thi trong lab | Bằng chứng/giới hạn |
| --- | --- | --- |
| S0 | Hành trình mua hàng Locust bình thường | Baseline nghiệp vụ; đối chứng riêng phải khớp cấu hình |
| S1 | Thử Service/cổng nội bộ | TCP attempt, không gọi mọi attempt là kết nối thành công |
| S2 | Caller ngoài quyền gọi gRPC payment | Client receipt/transaction UUID, server/native evidence |
| S3 | Shell, công cụ mạng, đọc token lab | 18 thao tác; actor giả định đã có thực thi, không phải khai thác CVE |
| S4 | Tải HTTP phụ nhẹ có giới hạn | Tách client tải phụ khỏi latency người mua; có trước/trong/hồi phục |
| S5 | Upload payload giả tới receiver lab ngoài mạng Pod | Đối chiếu client, receiver và kernel; không gọi là exfiltration Internet thực |

Đã chạy pilot, sửa verifier/observer và bổ sung đối chứng trước đo lặp. **Pilot, smoke, failed/interrupted không tự nhập vào cohort chính.** Nhãn `normal/attack/unknown` có căn cứ từ timeline/receipt/native; không gán mọi sự kiện trong pha attack là attack.

### Cohort lịch sử chính

Batch `batch-repeats-20261128T035224Z-2912209`: **24/24 case**, gồm S0–S5 mỗi họ ba lượt (18) và sáu control S4/S5. Có **5 case kế thừa đã kiểm + 19 case thu mới**, không phải 24 lượt mới liên tục.

| Nội dung | Kết quả lịch sử |
| --- | ---: |
| S0 measurement | 3 × 900 giây |
| S1 | 66 TCP attempts |
| S2 | 90 API calls |
| S3 | 54 thao tác |
| S4 | 2.606 request tải phụ thực gửi / 2.700 slot cấu hình |
| S5 | 180/180 upload, 11.796.480 byte payload giả |
| Đối chứng | 6/6 cặp khớp cấu hình |
| Normalized toàn pha | 3.085.301 dòng |
| Nhãn | normal 1.274.208; attack 6.038; unknown 1.805.055 |

S4 p95 người mua tăng trong ba cặp rồi giảm khi hồi phục; ba cặp không đủ cho kết luận nhân quả tổng quát. Có lỗi checkout lịch sử đã ghi rõ, không tuyên bố toàn bộ lịch sử zero error. Batch v1 từng dừng ở S5 control, giữ failed và bản tiếp nối riêng.

Hướng dẫn và kết quả: [experiments/README](Testbed_Online_Boutique/experiments/README.md), [USAGE](Testbed_Online_Boutique/experiments/USAGE.md), [S0–S5 review](Testbed_Online_Boutique/experiments/S0-S5-REVIEW.md), [REPEATS-FINAL](Testbed_Online_Boutique/experiments/REPEATS-FINAL.md), [sự cố/tái hiện](Testbed_Online_Boutique/experiments/REPEATS-RECOVERY.md). Script từng họ và verifier đều ở `experiments/`.

## 8. GĐ5 — chuẩn bị dữ liệu, detector và kiểm chứng, tuần 15–18

### 8.1. Hai loại output đầu vào

Pipeline offline trong `data-prep/`, chạy trên máy phân tích, không đặt việc xử lý Parquet dài lên worker 4 GB đang phục vụ ứng dụng.

1. **Canonical events:** từng hoạt động quan sát, có thời gian nanosecond, Pod UID, process/socket và tham chiếu raw.
2. **Window features:** một hàng theo run + Pod UID + mốc thời gian, **25 feature primary**; nhãn nằm bảng riêng.

Features có nhóm TCP attempt/send, bytes requested, đa dạng IP/cổng/Service, exec/exit/binary/shell/network-tool, file permission và chỉ báo thiếu dữ liệu. `scenario`, `phase`, receipt, tên actor, operation ID, nhãn/evidence không được đưa vào predictor. Metadata/sample ID chỉ để join/truy vết.

| Cấu hình | Lịch sử W | Bước S |
| --- | ---: | ---: |
| T10 | 10 giây | 10 giây |
| R5 | 5 giây | 1 giây |
| R10 | 10 giây | 1 giây |
| R30 | 30 giây | 1 giây |

Cửa sổ `[t-W,t)`, UTC/ns chính xác. Chỉ xuất window có event đủ điều kiện; không tự tạo Pod im lặng thành normal/all-zero. Feature dùng đủ nền + unknown; nhãn window là attack nếu có attack, nếu không có attack nhưng có unknown thì unknown, còn lại normal.

Chia theo **run/vòng**, không random dòng window: vòng 1 train, vòng 2 validation, vòng 3 test, mỗi split tám case; giữ cặp S4/S5 cùng split. Cohort đã từng được xem, nên test lịch sử không phải blind test. Một bài quản trị hợp lệ đã biết được giữ thành auxiliary ngoài cohort.

Dataset chính prepared đủ 24 run; Parquet/canonical lớn ở release và `derived/` được gitignore. [README dữ liệu](Testbed_Online_Boutique/data-prep/README.md), [dataset card](Testbed_Online_Boutique/data-prep/published/gd5-prep-v1/DATASET-CARD.md), [feature catalog](Testbed_Online_Boutique/data-prep/published/gd5-prep-v1/feature-catalog.md), [protocol](Testbed_Online_Boutique/data-prep/published/gd5-prep-v1/preparation-protocol.yaml), [split manifest](Testbed_Online_Boutique/data-prep/published/gd5-prep-v1/split-manifest.json).

### 8.2. Detector chốt ở v2.1

V1 dựng prior và chọn window trên train/validation; v2 thêm ServiceAccount/ancestry; v2.1 vá các lỗi phản ví dụ. **Không sửa v1/v2 lịch sử; không tune lại R5 theo test/holdout.**

| Mức | Rule hiện hành |
| --- | --- |
| high | `serviceaccount_policy_deviation`, `sensitive_file_permission`, `shell_descendant_network_tool`, `declared_service_edge` |
| notice | `shell_exec`, `network_tool_exec`, `unseen_exec_binary` |

Source identity từ Pod UID gắn namespace/ServiceAccount và snapshot hợp lệ. Thiếu identity thì abstain/count coverage, không mặc định attack. Context shell giới hạn lookback 30 giây/max 4 tầng theo policy. Shell/network tool đứng riêng có thể là quản trị hợp lệ nên không tự chặn.

Nhánh window được khóa là **R5-max-x1**: OR của bốn feature vượt threshold học từ train-normal. So sánh **`>`**, không phải `>=`:

| Feature | Threshold khóa |
| --- | ---: |
| tcp_attempt_rate | 1,0 |
| tcp_send_rate | 139,0 |
| bytes_requested_rate | 63.756,8 |
| distinct_destination_ports | 21,0 |

Model gốc `detection/results/v1/fitted.json` SHA-256: `cf2d8bfa94e6880d02fbffaed56ab79271a8025954e9cbe69776236fa6e7e656`. `locked.json` là căn cứ lựa chọn; các số này không phải ngưỡng chung cho mọi cluster.

Code: `detection/detect.py`, `improve_v2.py`, **`harden_v21.py`**, `policy-v2.json`. Policy thực được nghiệm thu trong `detection/results/v2.1/policy.json`. Đọc [V21.md](Testbed_Online_Boutique/detection/V21.md).

### 8.3. Audit và bài học từ audit sai

Audit chỉ đếm TP/FP/incident từng bị qua mặt bằng cách đổi lý do cảnh báo mà giữ số lượng. Đã làm mutation trên bản sao, giữ nguyên output gốc, rồi bổ sung `semantic_reference.py`, `semantic_release_gate.py`, audit window và regression tests. Tham chiếu không import predictor để tự chấm cùng chính nó.

Mức test GĐ5 cập nhật sau gate ngữ nghĩa là **51 test**; số 36 trong báo cáo cũ là lịch sử. Gate kiểm từng quyết định/lý do, raw reference, UID/namespace, time/parent, policy và incident; việc passed không có nghĩa policy bao quát mọi cuộc tấn công.

### 8.4. Holdout thời gian thu mới ngày 03/12

**Khác cohort lịch sử ở mục 7.** Batch mới đủ 24/24 case, sáu cặp đối chứng, toàn bộ thu mới sau khi đóng băng v2.1. Giữ code/model/ngưỡng, không fit lại. Đây là dữ liệu mới theo thời gian **trên cùng lab/các họ đã biết**, không phải tấn công chưa từng biết hoặc cluster độc lập.

| Đơn vị | TP | FN | FP | TN | Recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| High / event | 159 | 5.468 | 0 | 1.249.403 | 2,83% |
| R5 / window | 484 | 305 | 0 | 92.582 | 61,34% |

Có ít nhất một TP theo high OR R5 ở **15/15 attack runs**. Không diễn giải thành 100% event recall. S2 high khớp 102/102 event attack được gán nhãn trong ba lượt mới; S4/S5 dựa vào window. Unknown giữ riêng: R5 có 14.267 window unknown/488 cảnh báo unknown, không nhập vào mẫu số normal/attack.

Đã kiểm 1.518.898 quyết định event và 107.638 window R5; **196 file baseline** được giữ hash. Nguồn sự thật: [holdout RESULTS](Testbed_Online_Boutique/detection/holdout-20261203/RESULTS.md), [summary JSON](Testbed_Online_Boutique/detection/holdout-20261203/results-v21/summary.json), [data audit](Testbed_Online_Boutique/detection/holdout-20261203/data-audit.json), [result audit](Testbed_Online_Boutique/detection/holdout-20261203/result-audit.json), [frozen manifest](Testbed_Online_Boutique/detection/holdout-20261203/frozen.json).

## 9. GĐ6 — mitigation và kiểm lại nghiêm ngặt, tuần 19–22

### 9.1. Hai nhánh khác nhau

| Nhánh | Cách kích hoạt | Bằng chứng đã có |
| --- | --- | --- |
| NP automatic S2 | Tetragon → rule identity v2.1 → gate → cô lập nguồn opt-in | Event/decision → policy thực → client fail → rollback/expiry |
| Istio API | Bật policy theo lịch canary | mTLS peer SAN, caller/path, client gRPC status, log RBAC và checkout |

**Không gọi nhánh Istio là AuthorizationPolicy do detector tự sinh.** Tự động hóa đã được chứng minh ở nhánh NP. Mesh dùng Istio **1.32.1 minimal**, chỉ inject checkout/payment, một istiod ở w2; không namespace-wide injection/gateway.

Guard giữ ở payment:

- PeerAuthentication STRICT.
- AuthorizationPolicy ALLOW cho `boutique/checkoutservice`, POST `/hipstershop.PaymentService/Charge`, cổng 50051.
- Probe SA checkout dùng label riêng, không gia nhập Service checkout thật.

### 9.2. Bản nghiệm thu mới nhất

**NP v4 + API v5**, không gộp chúng thành một phiên bản detector mới.

| Kiểm tra | Kết quả ngày 07/12 |
| --- | --- |
| Unit/fault injection code | 19/19; API/process của nhóm này được mock |
| Negative fixtures của auditor | 3/3 bản sao sai bị từ chối, nguồn không bị sửa |
| NP v4 | 9/9 ca; observe/watch mỗi loại source 90/90 OK; auto 87/90 source fail và 3/90 thành công trước phản ứng |
| Positive controls NP | 270/270 RPC đúng quyền, 162/162 checkout, 27/27 RPC hồi phục |
| API v5 | 3/3 vòng; mỗi vòng source 4 OK trước/trong đổi policy + 26 PermissionDenied; 30/30 RPC đúng SA, 5/5 checkout |
| Đúng SA nhưng sai method | Mỗi vòng 3 UNIMPLEMENTED khi chưa guard; 3 PermissionDenied khi guard active; có log proxy |
| Plaintext | 3/3 bị từ chối, tách khỏi authorization |
| Guard cuối API | 3 deny kiểm thêm, 5 checkout kiểm thêm thành công sau gate kích hoạt |
| Guard/TTL thực API | Opt-out không chặn, stale UID/wrong-delete UID bị từ chối; lease 5s hết khoảng 6,017s |
| SIGKILL | Kill tiến trình tạo policy trước expiry; reaper độc lập xóa đúng UID khoảng 6,023s |
| Rollback/redeploy | Đã thực thi, phục hồi template gốc chính xác rồi dựng lại; deployment UID giữ nguyên |
| Trạng thái cuối | 3 node Ready, 11 app Pod khỏe, 2 Tetragon agent restart=0, istiod Ready, LG=0, không leftover probe/NP tạm |

NP audit mới kiểm **540 cảnh báo native**. Số 542 là lượt NP v2 cũ, không phải lượt mới. Các delta wall-clock/probe có độ phân giải/đồng hồ riêng; không lấy API ACK làm timestamp datapath đã chặn.

### 9.3. Những lỗi/giới hạn phải nhớ

Đã sửa: completed trước graceful cleanup; baseline có thể vốn unready; kiểm telemetry trễ/mất trước mutation; hoàn tác khi persistence/timer fail; partial startup close che lỗi gốc; dừng probe/xóa Pod đúng UID; JSON atomic replace.

API v4 mới từng fail ở vòng 2: caller nguồn Charge đã hồi phục nhưng caller checkout còn filter method cũ, trả PermissionDenied rồi hai UNIMPLEMENTED. **Giữ failed**, không mang vòng 1 sang v5. V5 đăng ký trước khi thu mới, chờ riêng caller checkout đạt ba UNIMPLEMENTED liên tiếp trong 30 giây, giữ mọi chuyển tiếp rồi đo baseline chính thức. Charge/checkout vẫn phải 100% thành công.

Một RPC còn lọt khi giữ guard cuối, và RPC/deny chuyển tiếp khi rollback, đều được lưu. Client giữ logical gRPC channel nhưng Envoy có thể thay TCP phía server. **Không chứng minh thu hồi tức thì trên cùng/mọi TCP cũ**. NP canary cũng cho 27/27 RPC sau thay đổi trên channel cũ tiếp tục OK; NP kiểm chặn kết nối mới.

Timer dùng systemd riêng, AccuracySec=1s, UID precondition. Thử SIGKILL là helper tạo quarantine, lease ngắn 5s; không phải phá toàn bộ stack. API server/systemd vẫn phải còn hoạt động; chưa chứng minh HA khi control plane mất.

Full báo cáo: [RECHECK-RESULTS](Testbed_Online_Boutique/mitigation/RECHECK-RESULTS.md), [README](Testbed_Online_Boutique/mitigation/README.md), [RUNBOOK](Testbed_Online_Boutique/mitigation/RUNBOOK.md), [nhật ký](Testbed_Online_Boutique/mitigation/IMPLEMENTATION-NOTES.md), [review-summary](Testbed_Online_Boutique/mitigation/recheck-20261206/review-summary.json).

## 10. Run IDs và code quan trọng cho phiên mới

| Mục | ID / file |
| --- | --- |
| Cohort GĐ4 lịch sử | `batch-repeats-20261128T035224Z-2912209` |
| NP GĐ6 mới đã nghiệm thu | `gd6-s2-20261207T083412Z-3941985` |
| Guard thực API | `gd6-guards-1796633857411557915` |
| SIGKILL | `gd6-crash-1796633957520811295` |
| Rollback thật | `gd6-rollback-1796567899566154496` |
| Setup mesh hiện hành | `gd6-mesh-setup-1796634003680521967` |
| API v4 lỗi được giữ | `gd6-mesh-1796634057506908754` |
| API v5 đã nghiệm thu/guard hiện tại | `gd6-mesh-1796634521680281830` |
| Batch v4 dừng đúng khi mesh fail | `gd6-strict-batch-1796633015509115498` |
| Latest index | `mitigation/recheck-20261206/run-index.json` |

| Chức năng | Đường dẫn dưới `Testbed_Online_Boutique/` |
| --- | --- |
| K3s/app | `cluster/`, `boutique/kustomization.yaml`, `boutique/upstream-v0.10.7.yaml` |
| Monitoring | `monitoring/values-s0.yaml`, `monitoring/README.md` |
| Telemetry | `telemetry/01-install.sh`, `02-smoke.sh`, `03-baseline.sh`, `normalize.py` |
| Scenario/đối chứng | `experiments/`, protocols/verifier/README từng họ |
| Chuẩn hóa/features | `data-prep/prepare.py`, `tools/inspect_sample.py`, `published/` |
| Detector frozen | `detection/harden_v21.py`, `results/v2.1/`, `results/v1/fitted.json`, holdout `frozen.json` |
| Tham chiếu độc lập | `detection/semantic_reference.py`, `semantic_release_gate.py`, `audit_frozen_windows.py` |
| Live S2 | `mitigation/live_s2.py`, `gd6_common.py`, `controller.py` |
| Run NP/mesh | `mitigation/run_s2.py`, `run_mesh.py`, `launch_pilot.py`, protocol v4/v5 |
| Mesh install/rollback | `mitigation/setup_mesh.py`, `mesh_policy.py`, `rollback_mesh.py`, `rollback_deployed.py` |
| Guards/fault | `run_guard_smoke.py`, `run_crash_smoke.py`, `test_guards.py`, `test_runtime_safety.py` trong mitigation |
| Auditor GĐ6 | `mitigation/audit_s2.py`, `audit_mesh.py`, `audit_guards.py`, `audit_crash.py`, `test_auditor_rejection.py` |
| Thu/publish từ Windows | root repo `tools/collect_gd6.py`, `tools/publish_gd6.py`, các tools holdout/report trước đó |

NP v5 chỉ là manifest khớp source hiện hành sau đổi wrapper/mesh; không gọi chín ca NP v4 là số đo v5. Khi cần tái hiện phiên bản cũ, lấy source snapshot trong đúng archive/protocol, không sửa hash để ép source mới chạy như cũ.

## 11. Artifact và GitHub Releases

| Bộ | Nơi tải / tính chất |
| --- | --- |
| Dataset GĐ5 từ cohort lịch sử | [gd5-data-v1-20261130](https://github.com/SonProCode/kernel-notes/releases/tag/gd5-data-v1-20261130), khoảng 243,6 MB; source/canonical/Parquet/report, có auxiliary riêng |
| Holdout mới sau đóng băng | [gd5-holdout-v1-20261203](https://github.com/SonProCode/kernel-notes/releases/tag/gd5-holdout-v1-20261203), khoảng 816,5 MB; 24 case mới + xử lý/đánh giá |
| GĐ6 pilot ban đầu | [gd6-s2-pilot-v1-20261206](https://github.com/SonProCode/kernel-notes/releases/tag/gd6-s2-pilot-v1-20261206), NP v2/API v3 và lịch sử lỗi |
| GĐ6 hậu kiểm mới nhất | [gd6-strict-recheck-20261207](https://github.com/SonProCode/kernel-notes/releases/tag/gd6-strict-recheck-20261207), **7 assets**, NP v4/API v5, guards/crash/full rollback, v4 failed, setup/batch, source/reports và SHA256SUMS |

Latest manifest: [mitigation/recheck-20261206/release.json](Testbed_Online_Boutique/mitigation/recheck-20261206/release.json). Nó có URL, byte count và digest từng asset do GitHub xác nhận. Public source bundle đã tải lại kiểm SHA, trang web đã kiểm byte khớp build.

`derived/`, `mitigation/vendor/`, `mitigation/bin/` và các delivery folder được gitignore. **Chỉ clone Git không có nghĩa đã có mọi raw/canonical/Parquet/binary cần replay.** Các dataset lớn nằm ở release; kết quả nhẹ và source nằm Git. Không tải lại/giải nén đè output cũ chỉ để chạy tiện hơn.

Môi trường phân tích dùng `data-prep/requirements.txt` và `detection/requirements.txt` (PyArrow >=17,<24 trong các file đó). CP dùng PyArrow **24.0.0 riêng ở `mitigation/vendor`** để nạp core cho live adapter; S2 live không xử lý Parquet/R5 trong đường phản ứng. Không đồng nhất hai môi trường bằng một lệnh upgrade toàn hệ thống. Binary Istio ở `mitigation/bin/` có URL/hash trong RUNBOOK.

## 12. Vào phiên mới: kiểm đọc trước, chưa đo lại

Trên Windows:

```powershell
cd D:\DoAnThacSi\kernel-notes
git status --short
git log -5 --oneline
```

Đọc bản bàn giao này, `RECHECK-RESULTS.md`, `review-summary.json`, `cluster-final.json` và frozen manifest. Sau đó nếu cần xem lab thực tế, SSH CP và dùng các lệnh chỉ đọc:

```bash
ssh sonth32@192.168.141.142
cd ~/Testbed_Online_Boutique
hostname
sudo k3s kubectl get nodes -o wide
sudo k3s kubectl -n boutique get pods -o wide
sudo k3s kubectl -n boutique get deployment loadgenerator
sudo k3s kubectl -n boutique get networkpolicies,authorizationpolicies,peerauthentications
sudo k3s kubectl -n telemetry get pods -o wide
sudo k3s kubectl -n istio-system get deployment istiod
sudo k3s kubectl top nodes
```

Các lệnh sau phục vụ truy cập, cần chạy có chủ đích và giữ terminal:

```bash
# Trên CP
sudo k3s kubectl -n boutique port-forward svc/frontend 8080:80
# Ở terminal Windows khác
ssh -N -L 8080:127.0.0.1:8080 sonth32@192.168.141.142
```

Mở `http://localhost:8080`. Grafana tương tự `monitoring-grafana 3000:80`, Prometheus `monitoring-kube-prometheus-prometheus 9090:9090`, kèm tunnel tương ứng. Xem monitoring README để lấy thông tin đăng nhập riêng.

Không chạy lại cài K3s/Helm/apply overlay/scale tải/pilot khi mục đích chỉ là đọc trạng thái. Apply overlay có thể đưa loadgenerator về 0 và thay đổi template; chạy NP trong môi trường đang có mesh/guard không phải tái hiện cohort không sidecar. Nếu muốn đo lại phải chọn đúng protocol, rollback có kiểm, output mới và trạng thái chuẩn bị tương ứng.

## 13. Những nguyên tắc cần giữ để kết quả còn dùng được

1. Raw, metadata, nhãn, protocol, kết quả cũ và **196 file frozen** giữ nguyên. Failed/interrupted phải giữ failed.
2. Không đổi unknown thành normal/attack thiếu căn cứ; không dùng nhãn/receipt/tên actor/scenario làm input dự đoán.
3. Không random chia các window cùng run sang train/test; không fit/tune theo test hoặc holdout đã xem.
4. Kernel event ≠ HTTP request ≠ window ≠ incident ≠ attack run. FPR=0 trong mẫu đã gán nhãn không phải không bao giờ báo nhầm.
5. 15/15 attack-run hit không phải 100% event recall; offline replay offset không phải live alert latency.
6. API ACK không phải hiệu lực tại mọi proxy. Caller A hồi phục không suy ra caller B đã hội tụ. Logical gRPC channel không đồng nhất cùng TCP.
7. UID/namespace và current ownership là căn cứ tác động/rollback; tên Pod có thể tái sử dụng. Policy NP cộng quyền với policy khác; cohort yêu cầu baseline biết rõ.
8. Không cô lập frontend/nạn nhân chỉ vì R5/tải cao. Auto hiện chỉ opt-in S2, một nguồn mỗi lượt, có rollback/TTL.
9. Không coi Pod Running, thư mục output có sẵn hay cờ passed cũ là bằng chứng đủ; kiểm terminal status, cleanup, source hashes và auditor.
10. VM có lúc đi trước đồng hồ Windows khoảng 143–147s; dùng giờ VM cho nhãn thực nghiệm, không chỉnh đồng hồ giữa phép đo. Ba VM clone từng có cùng SSH host public key; không dùng khóa SSH để suy workload identity, không bỏ kiểm host key tùy tiện.

## 14. Việc tiếp theo và điều chưa làm

GĐ7 trong đề cương là tuần 23–26: **đo đạc, phân tích, so sánh baseline và viết luận văn**. Chưa có một chiến dịch GĐ7 hoàn chỉnh với baseline/telemetry/mesh/mitigation tách thành các điều kiện hiệu năng được kiểm soát trước.

Hướng chuẩn bị hợp lý cho phiên sau: trước hết đối chiếu trạng thái hiện tại với snapshot, đọc kết quả và thống nhất protocol GĐ7. Sau đó mới chọn tải/thời gian/seed/placement, metric/delta, số lần lặp, cách tính latency/FPR/blast radius và kế hoạch rollback. Đây là việc cần lên kế hoạch tiếp, không phải đã được thực thi từ tài liệu bàn giao.

Đặc biệt: mesh thêm Envoy và thay Pod UID/đặc trưng mạng. R5 học trên baseline không mesh chưa tự được chứng minh tương đương sau mesh. Muốn đánh giá sau mesh cần cohort riêng, ghi đúng môi trường và giữ nguyên/đăng ký rõ việc chọn model; không âm thầm train lại bằng dữ liệu attack đã biết rồi gọi là holdout.

Người dùng muốn tiếng Việt dễ hiểu, ví dụ cụ thể, giải thích lệnh/script/README, bằng chứng có thể double-check, cập nhật GitHub và website. Ưu tiên hoàn tất công việc đã yêu cầu; ghi rõ phạm vi và lỗi thực, không hứa “hoàn hảo” hoặc tự chuyển giai đoạn khi người dùng đang yêu cầu kiểm giai đoạn cũ.

## 15. Đoạn mở đầu để copy sang phiên mới

Xem [BAT_DAU_PHIEN_MOI.md](BAT_DAU_PHIEN_MOI.md). Phiên mới nên đọc tài liệu và báo lại bối cảnh trước; chưa cần cài lại, đo lại hoặc thay đổi lab.
