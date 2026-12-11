# GĐ7 · Protocol đánh giá tổng thể (v1, sửa đổi đến v1.3)

> **Trạng thái:** **v1 — đóng băng ngày 10/12/2026**, trước khi thu số đo chính thức. SHA-256 của protocol và mọi công cụ nằm trong `protocol-v1-manifest.json`. Sửa sau thời điểm này phải tạo phiên bản mới; lượt đã chạy giữ nguyên.
>
> **Ghi chú 11/12/2026:** các sửa đổi sau đó được đánh số v1.1, v1.2, v1.3 thay vì v2, vì chúng chỉ đổi *bước kiểm tra trước khi đo* (v1.1, v1.2) và *công cụ tổng hợp* (v1.3); phần đo (tải, cửa sổ, truy vấn Prometheus, cách tính phân vị) không đổi. Mỗi bản có manifest mã băm riêng. Dòng tiêu đề và ghi chú này được sửa sau v1.3 (chỉ là văn bản), nên mã băm của riêng file này khác với manifest v1.3.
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

- **Điều kiện: C1 + responder `auto`** (Tetragon bật, **không mesh**). *Đính chính v0.1:* bản v0 ghi C3, nhưng Pod actor không có sidecar nên STRICT mTLS ở payment sẽ chặn ngay ở bước TLS, trước khi NetworkPolicy kịp phản ứng → không đo được độ trễ cô lập. GĐ6 cũng đo NP trong môi trường không mesh vì lý do này.
- Công cụ: chạy lại **nguyên vẹn** `mitigation/run_s2.py` của GĐ6 với protocol mới `evaluation/gd7-d-protocol.json` (cùng mã nguồn, cùng hash, cùng tiêu chí nghiệm thu; chỉ đổi danh sách ca). Mỗi ca là một Pod actor **mới**, opt-in, SA `default`; xen kẽ w1/w2; Locust gốc 10 users chạy nền như GĐ6.
- **10 ca auto**. Mỗi ca: RPC `Charge` mới mỗi 2 s, deadline 3 s, 30 lần như GĐ6. Phân tích bằng `evaluation/latency_d.py` (chỉ đọc kết quả).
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
| B1 · chỉ guard mesh (C2) | TCP có thể vẫn 11/11, nhưng Charge thất bại (actor không có sidecar nên bị STRICT mTLS từ chối) → giảm ở tầng API cho payment |
| B2 · sau khi NP cô lập tự động (C1 + responder auto) | 0/11 service; sau rollback trở lại như B0 |

Công cụ: `evaluation/blast_run.py --state B0|B1|B2`. Ở B2, chính các RPC `Charge` của actor kích hoạt rule S2 → responder cô lập → quét lại 22 đích trong thời hạn lease → gỡ policy → quét lần nữa để kiểm hồi phục.

- Mỗi trạng thái 3 lần. Báo: số service chạm được, % giảm so với B0, và riêng hành động nhạy cảm (Charge).
- Đây là phạm vi tiếp cận **của một Pod actor**, không mô phỏng attacker chiếm thêm Pod khác.

## 6. Quy tắc an toàn, dừng và lưu trữ

- Không sửa 196 file đóng băng của GĐ5, không sửa dữ liệu/run cũ. Mọi đầu ra vào `runs/gd7-*` mới; báo cáo vào `evaluation/`.
- Trước mỗi thao tác thay đổi: lưu JSON đối tượng; xóa chỉ khi khớp UID và nhãn owner (cách của GĐ6).
- **Dừng ngay và rollback về trạng thái xuất phát** nếu: Pod boutique không Ready > 60 s; RAM node > 90 %; lỗi checkout > 5 % trong một lượt; Tetragon hoặc mesh không khôi phục được; đồng hồ lệch > 100 ms.
- Lượt lỗi được giữ nguyên và ghi "failed" kèm lý do; chạy lại là lượt mới, không ghép phần đẹp.
- Một lượt thử nghiệm công cụ (pilot ngắn ở C2) được chạy trước và **không tính** vào kết quả.

## 7. Công cụ (thư mục `evaluation/`)

| File | Vai trò | Thay đổi cluster? |
|---|---|---|
| `gd7_common.py` | Đọc trạng thái lab, phân loại C0/C1/C2, truy vấn Prometheus | Không |
| `conditions.py` | `status`, `goto C0/C1/C2` (có `--check-only`) | Có, có lưu trước/sau và kiểm UID |
| `perf_run.py` | Một lượt đo khối P (Locust tạm, seed 42, ghim w1) | Chỉ tạo/xóa Pod Locust tạm |
| `perf_summary.py`, `perf_aggregate.py` | Tính p50/p95/p99, throughput, CPU/RAM; tổng hợp trung vị (min–max) | Không |
| `gd7-d-protocol.json` + `mitigation/run_s2.py` | Khối D, 10 ca auto | Như GĐ6 (Pod tạm, NP có lease) |
| `latency_d.py` | Dòng thời gian từng ca khối D | Không |
| `blast_run.py`, `blast_client.py` | Khối B | Pod actor tạm; B2 có NP lease |
| `test_gd7.py` | Test offline | Không |

## 7b. Việc cần làm trước khi đo

1. Viết script: chuyển điều kiện (có `--check-only`), chạy lượt đo P, xuất số liệu Prometheus, khối B, phân tích độ lệch offline; tận dụng `run_s2.py`/`live_s2.py` cho khối D bằng protocol JSON mới.
2. Test không cần lab (giống 19 test GĐ6) + chạy thử khô (dry-run) không đổi cluster.
3. Pilot ngắn, sửa công cụ nếu cần, rồi đóng băng protocol v1 (SHA-256).
4. Đo chính thức: P → D → B. Viết báo cáo kết quả, bảng, biểu đồ; cập nhật website.

## Quyết định đã chốt (10/12/2026)

Người thực hiện đồng ý triển khai GĐ7 theo các phương án đề xuất dưới đây (Q1–Q6). Bản này là **v0.1**: v0 + đính chính điều kiện của khối D/B2 + công cụ đo. Sẽ đóng băng v1 (SHA-256) sau khi pilot các khối đạt.

## Quyết định cần chốt (bảng gốc của v0)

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

## Nhật ký pilot trước khi đóng băng (10/12/2026, không tính vào kết quả)

| Lượt | Kết quả | Ghi chú |
|---|---|---|
| `gd7-perf-C2-pilot1` | **failed** | Lỗi công cụ: đếm cả Pod Locust tạm vào 11 Pod ứng dụng → sửa `observe()` chỉ đếm Pod ứng dụng |
| `gd7-perf-C2-pilot2` | đạt | 264 request, 0 lỗi; p95 107 ms; Tetragon ~90 mcore, sidecar ~7,5 mcore |
| `gd7-blast-B1-pilot1` | **failed** | Lỗi công cụ: chưa tạo thư mục `actor-setup` trước `prepare_s2` → sửa |
| `gd7-blast-B1-pilot2` | đạt | TCP 11/11 service; `Charge` 3/3 `UNAVAILABLE` (STRICT mTLS) |
| `gd7-cond` C2→C1 | đạt | gỡ 2 guard theo UID, khôi phục template từ `gd6-mesh-setup-1796634003680521967`, istiod → 0 |
| `gd7-blast-B0-pilot1` | đạt | 11/11 service, `Charge` 3/3 OK |
| `gd7-blast-B2-pilot1` | đạt | trước cô lập 1 RPC lọt, 29 bị chặn; khi cô lập 0/11 service; sau rollback 11/11 |
| `gd6-s2-20261210T032951Z-896290` (khối D, 1 ca) | đạt | tấn công→Tetragon 0,06 s; →quyết định 0,25 s; →API ACK 0,59 s; →RPC lỗi đầu 1,11 s |
| `gd7-cond` C1→C0, `gd7-perf-C0-pilot3`, `gd7-cond` C0→C2 | đạt | tắt/bật Tetragon và dựng lại mesh + guard mới (owner `gd7-cond-…`) |
| `gd7-blast-B1-pilot3` | đạt | guard dựng lại vẫn từ chối `Charge` 3/3 |

Bài học vận hành: lệnh dài phải chạy bằng `nohup` trên lab-cp; phiên SSH bị cắt không được làm dừng lượt đo.

Giới hạn ghi nhận từ pilot: actor của khối B không có sidecar, nên B1 cho thấy tác dụng của **STRICT mTLS**; phần phân quyền theo ServiceAccount (ALLOW) đã được GĐ6 kiểm bằng caller có mesh và không đo lại ở đây.

## Thứ tự chạy chính thức

`evaluation/gd7-batch-v1.sh`: khối P 3 lần lặp theo thứ tự xoay; khối B (B0, B2 ở C1; B1 ở C2) và khối D (10 ca ở C1) chèn vào lần lặp 3 khi lab đang ở đúng điều kiện. Batch dừng ở lỗi đầu tiên.

Mức tải L2 (30 users, Q2): pilot C0 có 0 lỗi nên L2 được giữ. L2 chạy thành batch riêng **sau** batch v1 (cùng khối P, cùng thứ tự xoay, `--users 30`), để batch v1 kết thúc trong một buổi.

## Sửa đổi v1.1 (10/12/2026) · batch v1 dừng giữa chừng

**Chuyện gì xảy ra.** Batch v1 chạy xong 4 lượt của lần lặp 1 (C0, C1, C2, C3 đều `completed`). Đến lượt `P rep2 C3` (`gd7-perf-C3-rep2-1796879183842944533`), sau warm-up, bước *kiểm tra Tetragon có ghi sự kiện không* gọi `kubectl logs --since=60s` lên agent ở lab-w1 và lệnh này treo quá 60 s → `TimeoutExpired` → lượt đo bị đánh dấu **failed**, batch dừng đúng quy tắc. Phần dọn dẹp chạy sạch (`cleanup_errors: []`): Pod Locust đã xoá, responder đã đóng, không còn NetworkPolicy, lab vẫn ở C2, 11/11 Pod khỏe.

**Đây là lỗi công cụ, không phải lỗi hệ thống được đo.** Đo lại ngay sau đó, cùng lệnh chỉ mất ~0,2 s trên cả hai agent; Tetragon không restart. Đây là một lần nghẽn tạm thời khi đọc log qua kubelet.

**Sửa gì.** Chỉ một chỗ trong `perf_run.py`: bước kiểm tra trên được thử lại tối đa 3 lần (mỗi lần timeout 60 s, nghỉ 5 s); lần thử lại được ghi vào `status.json` (`tetragon_log_read_retries`). Phần đo (Locust, cửa sổ đo, truy vấn Prometheus, cách tổng hợp) **không đổi**, nên 4 lượt `rep1` đã chạy vẫn dùng được cùng các lượt mới.

**Chạy tiếp.** `gd7-batch-v1-resume.sh` chạy phần còn lại theo đúng thứ tự cũ, bắt đầu lại từ `P rep2 C3` (lượt mới, lượt failed vẫn giữ). Mã băm mới ghi ở `protocol-v1.1-manifest.json`; `protocol-v1-manifest.json` giữ nguyên làm bằng chứng của bản v1.

## Sửa đổi v1.2 (10/12/2026) · bước kiểm tra Tetragon báo sai lần nữa

**Chuyện gì xảy ra.** Sau khi chạy tiếp theo v1.1, ba lượt `P rep2 C3`, `P rep2 C2` và bước chuyển sang C1 đều đạt. Lượt `P rep2 C1` (`gd7-perf-C1-rep2-1796895930034890657`) dừng vì bước kiểm tra đếm được **0** sự kiện `boutique-tcp-connect` trên lab-w2 (lab-w1: 3876). Lượt này giữ là **failed**, dọn dẹp sạch.

**Kiểm chứng: Tetragon vẫn chạy, bước kiểm tra sai.** Bộ đếm của chính Tetragon trong Prometheus (`tetragon_policy_events_total`, policy `boutique-tcp-connect`) cho thấy lab-w2 ghi đều **58–80 sự kiện/giây** trong suốt khoảng thời gian đó; agent không restart. Nguyên nhân: bước kiểm tra đọc log container `export-stdout` qua kubelet, mà log này bị kubelet **xoay vòng (rotate) vài phút một lần**; đúng lúc vừa xoay thì `--since=60s` trả về gần như rỗng. Lỗi v1.1 (treo khi đọc log) có cùng gốc: đọc log container không phải nguồn tin cậy cho bước này.

**Sửa gì.** Bước kiểm tra giờ dùng bộ đếm Prometheus ở trên: mỗi node phải có tốc độ sự kiện `boutique-tcp-connect` > 0 trong 1 phút trước khi đo (`tetragon_policy_events_per_s` trong `status.json`). Số đếm từ log vẫn được ghi để tham khảo nhưng không còn quyết định dừng. Phần đo không đổi.

**Chạy tiếp.** `gd7-batch-v1-resume2.sh` chạy phần còn lại, bắt đầu lại từ `P rep2 C1`. Mã băm ở `protocol-v1.2-manifest.json`; manifest v1 và v1.1 giữ nguyên.

## Batch L2 (10/12/2026) · tải 30 users

Batch v1 (L1) đã xong, kết quả ở [RESULTS-GD7.md](RESULTS-GD7.md). Theo Q2, chạy thêm **khối P với 30 users** bằng `gd7-batch-l2.sh`: cùng 4 điều kiện, 3 lần lặp, cùng thứ tự xoay, cùng thời lượng; nhãn `l2-rep1..3`. Khối B và D không chạy lại vì không phụ thuộc mức tải. Công cụ đo giữ nguyên v1.2; chỉ thêm tuỳ chọn `--users` cho `perf_aggregate.py` để không trộn lượt 10 users và 30 users (mặc định 10, nên bảng L1 không đổi). Mã băm ở `protocol-v1.3-manifest.json`.

## Hậu kiểm độc lập (11/12/2026)

`audit_gd7.py` đọc lại dữ liệu thô của từng lượt, **không dùng lại** mã tính toán của `perf_summary.py`/`perf_aggregate.py`, và kiểm:
- trạng thái lab trước/sau mỗi lượt đúng điều kiện (số agent Tetragon, istiod, sidecar, guard) và lab sạch (11/11 Pod, không NetworkPolicy, không Pod thí nghiệm);
- cửa sổ đo 600 s, warm-up ≥ 300 s, seed 42;
- tính lại số request, số lỗi, p50/p95/p99 từ `locust.log` và so với `summary.json`;
- đủ điểm dữ liệu Prometheus; CPU telemetry ≈ 0 ở C0 và > 20 mcore khi bật Tetragon;
- responder chỉ chạy ở C3 và chỉ `observe`;
- blast: điều kiện lab, đủ 22 đích, đếm lại service chạm được từ `sweep.ndjson`;
- khối D: đủ 10 ca `passed`, traffic hợp lệ nguyên vẹn;
- không có hai lượt nào chạy chồng thời gian.

Kết quả: **34/34 lượt không có sai lệch** (24 lượt P, 9 lượt B, 1 lượt D), không lượt nào chồng thời gian ([audit-gd7.json](audit-gd7.json)). Request đầu tiên của Locust đến trước mốc `spawned` đúng khoảng thời gian sinh user (~9 s với 10 users, ~29 s với 30 users, spawn 1 user/s), nên đồng hồ worker và CP lệch nhau dưới ~1 s. Vì vậy **không cần chạy lại lượt nào**.

Ghi chú nhỏ: trường `protocol` trong `status.json` của các lượt P vẫn ghi `gd7-perf-v0` (hằng số cũ trong `perf_run.py`). Phiên bản thật của mã đã chạy được xác định bằng `sources_sha256` trong cùng file.
