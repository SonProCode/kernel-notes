# GĐ7 · Protocol đánh giá tổng thể (bản nháp v0)

> **Trạng thái:** bản nháp, **chưa duyệt, chưa viết code đo, chưa chạy gì trên lab**. Ngày soạn: 10/12/2026.
> Khi người thực hiện duyệt xong các mục ở phần [Quyết định cần chốt](#quyet-dinh-can-chot), bản này được đóng băng thành v1 (ghi SHA-256) **trước** khi thu bất kỳ số đo chính thức nào. Sửa sau khi đã đo phải tạo phiên bản mới, lượt cũ giữ nguyên.

## GĐ7 để làm gì?

GĐ1–GĐ6 đã **xây xong hệ thống**: có lab, có telemetry eBPF, có dữ liệu tấn công, có detector và có cơ chế chặn. Nhưng luận văn không chỉ cần chứng minh "hệ thống chạy được", mà phải trả lời bằng con số: **hệ thống tốt đến đâu và phải trả giá bao nhiêu?** GĐ7 là giai đoạn đo đạc để trả lời việc đó. Theo đề cương, đây là tuần 23–26: "đo đạc, phân tích kết quả, so sánh baseline, viết luận văn".

Ví dụ đời thường: lắp camera và bảo vệ cho một cửa hàng xong, chủ cửa hàng sẽ hỏi ba câu:

1. **Có bắt được trộm không, và bắt nhanh cỡ nào?** Đây là detection rate, precision, độ trễ phát hiện và độ trễ phản ứng.
2. **Khi bị chặn, trộm còn đi được tới bao nhiêu quầy?** Đây là blocked attack ratio và blast radius.
3. **Khách mua hàng có bị chậm hơn, cửa hàng có tốn thêm điện không?** Đây là request latency, throughput và CPU/RAM overhead.

GĐ7 nối với câu hỏi nghiên cứu như sau:

| Câu hỏi nghiên cứu trong đề cương | Phần GĐ7 trả lời |
|---|---|
| CH2. Rule-based có đủ cho kịch bản đơn giản không? | Tổng hợp kết quả holdout GĐ5 và độ trễ live ở khối D |
| CH4. Zero Trust giảm blast radius đến mức nào? | Khối B |
| CH5. Runtime security và mesh làm chậm ứng dụng bao nhiêu? | Khối P |

**Đầu ra của GĐ7:** các bảng số liệu và biểu đồ có thể đưa thẳng vào chương "Thực nghiệm và đánh giá" của luận văn, kèm các giới hạn được ghi rõ ràng.

Điều GĐ7 **không** làm: không xây thêm detector, không chỉnh lại ngưỡng, không đổi kịch bản tấn công. GĐ7 chỉ đo hệ thống đã đóng băng.

## Vì sao cần protocol trước khi đo?

Ví dụ: nếu đo xong mới chọn "lấy p95 của 3 lượt đẹp nhất", kết quả sẽ thiên lệch mà người đọc không biết. Protocol ghi trước *đo cái gì, đo bao lâu, lặp mấy lần, lượt nào bị loại vì lý do gì*. Đây là cùng nguyên tắc đã dùng ở GĐ5 (khóa ngưỡng trước test) và GĐ6 (đăng ký v2–v5 trước khi thu).

## 1. Trạng thái xuất phát (kiểm ngày 10/12/2026, chỉ đọc)

- 3 node Ready, K3s v1.35.9, kernel 5.15.0-198; RAM dùng ~48–50 %/node, CPU 2–4 % lúc nghỉ.
- 11 Pod Online Boutique Running, **cùng UID với snapshot 07/12**; checkout/payment có sidecar (2/2).
- Không NetworkPolicy; còn guard mesh `gd6-payment-strict` (STRICT) và `gd6-pay-auth-301d0e0c1e5d436c` (ALLOW).
- Tetragon 2 agent, 0 restart, 2 TracingPolicy; istiod 1/1; monitoring 7 Pod; loadgenerator = 0.
- Không còn responder/timer GĐ6 nào chạy.

Trước mỗi ngày đo, chạy lại đúng các lệnh này. Nếu khác trạng thái trên (Pod mới, policy lạ, node NotReady…), **dừng và ghi lại**, chưa đo.

## 2. Câu hỏi GĐ7 phải trả lời (theo đề cương mục 10)

| Nhóm | Chỉ số | Đã có từ GĐ5–GĐ6? | GĐ7 làm gì |
|---|---|---|---|
| Bảo mật | Detection rate, precision, FPR | Có (holdout 03/12, đóng băng) | **Không đo lại, không fit lại.** Trích bảng từ holdout + thêm FP live trên traffic thường (khối P) |
| Bảo mật | Detection latency | S2 live 3 ca: sự kiện → quyết định 0,21–1,14 s | Khối D: lặp nhiều ca S2, tính từ lúc tấn công bắt đầu; S1/S3/S4/S5 báo độ lệch offline |
| Bảo mật | Mitigation latency | S2 3 ca: quyết định → API ACK 0,44–0,48 s; ACK → RPC lỗi đầu 0,39–1,36 s | Khối D: lặp, tách từng đoạn |
| Hiệu năng | CPU/RAM overhead | **Chưa** | Khối P: bật/tắt từng lớp |
| Hiệu năng | p50/p95/p99 latency, throughput | Chỉ có p95 trong S4 (không phải overhead) | Khối P |
| Giảm thiểu | Blocked attack ratio | NP 87/90, mesh 26/30 mỗi vòng | Khối D tính lại trên nhiều ca |
| Giảm thiểu | Blast radius reduction | **Chưa** | Khối B |

## 3. Khối P · Chi phí hiệu năng (overhead)

### 3.1 Bốn điều kiện (bậc thang)

| Mã | Tetragon | Sidecar + guard Istio (checkout, payment) | Responder `live_s2` | Ví dụ để hiểu |
|---|---|---|---|---|
| **C0** | tắt | gỡ; istiod scale 0 | không | "Cửa hàng không có camera, không bảo vệ" |
| **C1** | bật (2 TracingPolicy như GĐ6) | gỡ; istiod scale 0 | không | Có camera ghi hình |
| **C2** | bật | bật (như lab hiện tại) | không | Camera + bảo vệ kiểm thẻ ở quầy thanh toán |
| **C3** | bật | bật | chạy chế độ `watch` trên CP | Thêm người ngồi xem camera và sẵn sàng khóa cửa |

Overhead của từng lớp = hiệu số giữa hai bậc liền kề (C1−C0 là chi phí Tetragon, C2−C1 là chi phí mesh chọn lọc, C3−C2 là chi phí detector live).

Giới hạn cần ghi rõ trong luận văn: mesh chỉ gắn **2/11 service**, nên đây là chi phí *mesh chọn lọc*, không phải mesh toàn hệ. Monitoring (Prometheus/Grafana) bật ở mọi điều kiện vì cần để đo; nó là hằng số chung, không tính vào overhead.

### 3.2 Cách chuyển điều kiện (đều có bước lưu trạng thái và rollback)

- **Tắt/bật Tetragon (đề xuất):** lưu JSON DaemonSet, rồi patch thêm `nodeSelector` trỏ tới nhãn không node nào có → agent dừng, operator và 2 TracingPolicy vẫn còn. Bật lại = gỡ đúng patch đó. Kiểm sau khi bật: 2 agent Ready, có sự kiện `tcp_sendmsg` mới của boutique trong 60 s. *Phương án khác:* `helm uninstall` rồi cài lại cùng `values-tetragon.yaml` (chậm hơn, rủi ro cấu hình lệch).
- **Gỡ mesh:** `rollback_deployed.py --check-only` trước, rồi chạy thật (script có sẵn từ GĐ6: kiểm UID/template, xóa đúng 2 guard, khôi phục template không sidecar). Sau đó scale istiod về 0 và ghi lại.
- **Bật lại mesh:** scale istiod 1 → `setup_mesh.py` → cài guard bằng đường giữ guard của `run_mesh.py` như v5. Việc này tạo Pod checkout/payment **mới (UID mới)**: ghi lại, không coi là lỗi.
- **C3:** chạy `controller.py`/`live_s2` ở `watch` (chỉ đọc log, không tạo policy) suốt lượt đo.

### 3.3 Tải

- Dùng Locust có instrument của S4/S5 (`locust_wrapper.py`), **seed cố định 42**, chạy Pod tạm ghim cố định trên **w1** ở mọi điều kiện (loadgenerator gốc vẫn = 0).
- **Mức L1 = 10 users, spawn rate 1** (giống GĐ2–GĐ6, so sánh được với dữ liệu cũ).
- Mức L2 (tùy chọn, xem quyết định Q2): 30 users, để thấy ảnh hưởng khi hệ bận hơn. Trước khi đưa L2 vào protocol phải chạy thử để chắc lỗi checkout < 1 % ở C0.
- Seed chỉ cố định chuỗi lựa chọn ngẫu nhiên của Locust; thứ tự request song song vẫn có thể khác giữa các lượt. Vì vậy cần lặp (3.5).

### 3.4 Một lượt đo

| Pha | Thời gian | Ghi gì |
|---|---|---|
| Kiểm trước (preflight) | ~1 phút | trạng thái cluster, đúng điều kiện, không Pod thí nghiệm sót, chênh đồng hồ (chrony) 3 node |
| Ổn định sau khi chuyển điều kiện | ≥ 120 s | — |
| Warm-up có tải | 300 s | **loại khỏi số đo** |
| Đo | 600 s | Locust: mọi request (thời gian, mã lỗi); Prometheus: CPU/RAM |
| Cooldown | 120 s | kiểm Pod còn khỏe |

Chỉ số trong cửa sổ đo:

- **Người dùng:** p50/p95/p99 toàn bộ và riêng `/cart/checkout`; throughput (request/s đạt được); tỉ lệ lỗi.
- **Node:** CPU = `1 − rate(idle)` từng node; RAM = `MemTotal − MemAvailable`.
- **Theo namespace/container:** CPU và working-set RAM của `boutique` (tách riêng container `istio-proxy`), `telemetry`, `istio-system`; với C3 thêm CPU/RSS của tiến trình `live_s2` trên CP (đọc `/proc`).
- **FP live (C3):** số quyết định `serviceaccount_policy_deviation` trên traffic thường. Kỳ vọng 0; nếu khác 0 phải báo đúng số, không loại bỏ.

Throughput ở đây là thông lượng đạt được với 10 users cố định (hệ khép kín), không phải thông lượng tối đa. Nếu cần "năng lực tối đa" phải thêm thí nghiệm tăng tải riêng (ngoài phạm vi v0).

### 3.5 Lặp và thứ tự

- **3 lần lặp mỗi điều kiện** (đề xuất tối thiểu; xem Q1).
- Thứ tự xoay để tránh "càng về sau càng chậm" bị gán nhầm cho điều kiện: lần 1 `C0→C1→C2→C3`, lần 2 `C3→C2→C1→C0`, lần 3 `C0→C1→C2→C3`. Kết thúc ở C3 → tắt responder → lab trở về đúng trạng thái xuất phát (C2).
- Thời gian ước tính: ~19 phút/lượt × 12 lượt + chuyển điều kiện ≈ **5–6 giờ**, chia 2 buổi.

### 3.6 Cách báo kết quả

- Mỗi chỉ số: trung vị và khoảng (min–max) của 3 lần, kèm hiệu số so với bậc trước.
- Nếu khoảng của hai điều kiện chồng lên nhau → viết "**chưa phân biệt được** với 3 lần lặp", không kết luận có/không overhead.
- Không dùng kiểm định thống kê để tuyên bố "có ý nghĩa" khi chỉ có 3 mẫu.

## 4. Khối D · Độ trễ phát hiện và phản ứng (S2 live)

- Điều kiện C3, responder chế độ `auto`; mỗi ca là một Pod actor **mới**, opt-in, SA `default`; xen kẽ w1/w2. Tải L1 chạy nền.
- **10 ca** (đề xuất). Mỗi ca: RPC `Charge` mới mỗi 2 s, deadline 3 s, 30 lần như GĐ6.
- Dòng thời gian mỗi ca:

```
t_attack   actor gửi RPC đầu tiên (receipt, đồng hồ worker)
t_event    Tetragon ghi tcp_connect/sendmsg (kernel, đồng hồ worker)
t_decision live_s2 ra quyết định (đồng hồ CP)
t_ack      API server nhận NetworkPolicy (đồng hồ CP)
t_block    RPC thất bại đầu tiên của actor (đồng hồ worker)
```

- Báo cáo: `t_event−t_attack`, `t_decision−t_event` (detection latency), `t_ack−t_decision`, `t_block−t_ack` (mitigation latency), và tổng `t_block−t_attack`. Các hiệu giữa node khác nhau kèm biên sai số đồng hồ (chrony đo trước/sau mỗi ca).
- `t_block` gồm cả deadline và nhịp RPC → chỉ là **cận trên** của thời điểm datapath có hiệu lực (giống ghi chú GĐ6).
- Blocked attack ratio = RPC tấn công thất bại / tổng RPC tấn công, báo cả số RPC lọt trước phản ứng.
- Kiểm an toàn mỗi ca: 30 RPC hợp lệ từ checkout và checkout của người mua vẫn thành công; policy hết hạn được reaper xóa đúng UID.

**S1/S3/S4/S5 (không chạy live):** chỉ có detector offline. Tính *độ lệch phát hiện khi chạy lại* = thời điểm cảnh báo đúng đầu tiên − thời điểm bắt đầu tấn công trong receipt, đọc từ kết quả holdout đã đóng băng (không fit lại, không đổi ngưỡng; script mới, đầu ra thư mục mới). Ghi rõ đây không phải độ trễ thời gian thực.

## 5. Khối B · Blast radius (kẻ tấn công còn chạm được bao nhiêu service)

- Actor: Pod opt-in, SA `default`, trên w1. Dùng lại danh sách **22 đích của S1** (11 Service × cổng thật + cổng 65000) và thêm 1 RPC `Charge`.
- "Chạm được" một service = TCP connect thành công tới cổng thật của nó; với payment ghi thêm kết quả RPC `Charge`.

| Trạng thái | Kỳ vọng (giả thuyết, cần đo) |
|---|---|
| B0 · không bảo vệ (C1) | ~11/11 service, Charge OK |
| B1 · chỉ guard mesh (C2) | TCP có thể vẫn 11/11, nhưng Charge bị `PermissionDenied` → giảm ở tầng API cho payment |
| B2 · sau khi NP cô lập tự động (C3 auto) | 0/11 service |

- Mỗi trạng thái 3 lần. Báo: số service chạm được, % giảm so với B0, và riêng hành động nhạy cảm (Charge).
- Đây là phạm vi tiếp cận **của một Pod actor**, không mô phỏng attacker chiếm thêm Pod khác.

## 6. Quy tắc an toàn, dừng và lưu trữ

- Không sửa 196 file đóng băng của GĐ5, không sửa dữ liệu/run cũ. Mọi đầu ra vào `runs/gd7-*` mới; báo cáo vào `evaluation/`.
- Trước mỗi thao tác thay đổi: lưu JSON đối tượng; xóa chỉ khi khớp UID và nhãn owner (cách của GĐ6).
- **Dừng ngay và rollback về trạng thái xuất phát** nếu: Pod boutique không Ready > 60 s; RAM node > 90 %; lỗi checkout > 5 % trong một lượt; Tetragon hoặc mesh không khôi phục được; đồng hồ lệch > 100 ms.
- Lượt lỗi được giữ nguyên và ghi "failed" kèm lý do; chạy lại là lượt mới, không ghép phần đẹp.
- Một lượt thử nghiệm công cụ (pilot ngắn ở C2) được chạy trước và **không tính** vào kết quả.

## 7. Việc cần làm trước khi đo

1. Viết script: chuyển điều kiện (có `--check-only`), chạy lượt đo P, xuất số liệu Prometheus, khối B, phân tích độ lệch offline; tận dụng `run_s2.py`/`live_s2.py` cho khối D bằng protocol JSON mới.
2. Test không cần lab (giống 19 test GĐ6) + chạy thử khô (dry-run) không đổi cluster.
3. Pilot ngắn, sửa công cụ nếu cần, rồi đóng băng protocol v1 (SHA-256).
4. Đo chính thức: P → D → B. Viết báo cáo kết quả, bảng, biểu đồ; cập nhật website.

## Quyết định cần chốt

| # | Câu hỏi | Đề xuất |
|---|---|---|
| Q1 | Mỗi điều kiện lặp mấy lần? | 3 lần (~5–6 giờ). 5 lần chắc hơn nhưng ~9–10 giờ |
| Q2 | Thêm mức tải L2 (30 users)? | Có, nếu pilot cho thấy C0 không lỗi; nếu không thì chỉ L1 |
| Q3 | Cách tắt Tetragon? | Patch `nodeSelector` (giữ nguyên cấu hình, khôi phục nhanh) |
| Q4 | Thêm điều kiện "chỉ mesh, không Tetragon"? | Không bắt buộc; thêm nếu muốn tách hoàn toàn chi phí mesh (+3 lượt) |
| Q5 | Làm phần mở rộng S5 (egress allowlist tĩnh chặn lab-cp:18080)? | Để sau cùng, chỉ khi còn thời gian |
| Q6 | Số ca khối D? | 10 ca |

## Ghi chú đính chính

Số độ trễ S2 trong bảng mục 2 lấy trực tiếp từ `mitigation/recheck-20261206/np-audit.json` (3 ca auto): sự kiện → quyết định 208,7 / 635,2 / 1.137,8 ms; quyết định → ACK 441,3 / 447,4 / 483,8 ms; ACK → RPC lỗi đầu 388,5 / 924,1 / 1.355,3 ms. Đây là chênh lệch đồng hồ giữa các node, chỉ mang tính gần đúng.
