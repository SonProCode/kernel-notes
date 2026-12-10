# GĐ7 · Kết quả đánh giá tổng thể (batch v1, tải 10 users)

Cập nhật 10/12/2026. Batch chạy trên lab từ 03:47 đến 13:04 UTC theo [protocol](PROTOCOL-GD7.md) v1 → v1.1 → v1.2. Đây là kết quả **mức tải L1 (10 users)**; mức tải L2 (30 users) chưa chạy.

## GĐ7 để làm gì? (nhắc lại một dòng)

GĐ1–GĐ6 xây xong hệ thống. GĐ7 trả lời bằng con số: **hệ thống bắt và chặn tốt đến đâu, và phải trả bao nhiêu tài nguyên, độ trễ cho việc đó.** Giống chủ cửa hàng vừa lắp camera và thuê bảo vệ: muốn biết bắt trộm nhanh cỡ nào, trộm còn đi được bao nhiêu quầy, và khách có bị chậm hơn không.

## Tóm tắt trong 6 câu

1. **Chặn đường di chuyển ngang:** khi bị cô lập tự động, Pod tấn công từ chạm được **11/11 service** xuống **0/11**, cả 3 lần lặp; gỡ cô lập thì trở lại 11/11.
2. **Tốc độ:** từ lúc tấn công đến khi Tetragon thấy mất ~0,7 ms; từ sự kiện đến khi NetworkPolicy có hiệu lực ở API mất trung vị **~1,0 s** (0,52–1,60 s, 10 ca).
3. **Mức chặn:** 290/300 RPC tấn công bị chặn (**96,7 %**); mỗi ca đúng 1 RPC đầu lọt vì tới trước khi policy kịp áp. 300/300 RPC hợp lệ và 180/180 lượt mua hàng vẫn thành công.
4. **Chi phí lớn nhất là Tetragon:** ~**79 millicore** CPU và ~**422 MiB** RAM cho 2 agent; độ trễ p95 của web tăng từ ~57 ms lên ~94 ms. Mesh (2 sidecar) chỉ thêm ~10 millicore và ~110 MiB; responder làm CPU máy CP tăng từ ~6,8 % lên ~13,6 %.
5. **Không có lỗi do giám sát:** throughput giữ 2,2 request/s, tỉ lệ lỗi request ≤ 0,16 % ở mọi lượt.
6. **Phát hiện mới, quan trọng:** khi chạy cùng Istio, rule S2 đã đóng băng **báo nhầm ~82 lần/phút** từ chính sidecar của paymentservice (`pilot-agent`, `envoy`). Ở chế độ chỉ theo dõi nên không có hành động nào, nhưng **không được bật phản ứng tự động khi có mesh** nếu chưa xử lý điểm này.

## 1. Khối P · Chi phí hiệu năng

Mỗi điều kiện 3 lượt, thứ tự xoay (C0→C3, C3→C0, C0→C3). Mỗi lượt: Locust 10 users, seed 42, warm-up 5 phút, đo 10 phút (~1.300 request). Số trong bảng: **trung vị (min–max)**. Hai khoảng min–max chồng nhau thì coi là **chưa phân biệt được**.

| Điều kiện | Nghĩa |
|---|---|
| C0 | Không Tetragon, không mesh (đối chứng) |
| C1 | + Tetragon (2 TracingPolicy) |
| C2 | + Istio: sidecar ở checkout/payment, STRICT mTLS + ALLOW `Charge` |
| C3 | + responder `live_s2` chế độ watch trên máy CP |

| Chỉ số | C0 | C1 | C2 | C3 |
|---|---|---|---|---|
| Throughput (request/s) | 2,2 (2,1–2,2) | 2,2 (2,2–2,2) | 2,2 (2,2–2,2) | 2,2 (2,1–2,2) |
| Tỉ lệ lỗi | 0 % (0–0,08 %) | 0 % | 0 % | 0 % (0–0,16 %) |
| p50 (ms) | 22,3 (22,0–24,0) | 27,2 (26,8–31,5) | 26,9 (26,7–27,8) | 28,6 (28,1–28,9) |
| p95 (ms) | **56,6** (51,0–76,6) | **93,7** (93,5–108,6) | 91,9 (86,6–104,0) | 92,5 (90,4–99,7) |
| p99 (ms) | 89,1 (86,8–106,2) | 158,5 (156,0–187,6) | 162,2 (134,8–**1.302**) | 137,4 (118,4–173,7) |
| p95 checkout (ms) | 78,1 (70,3–97,7) | 112,7 (110,1–120,4) | 105,9 (105,9–134,9) | 126,5 (109,7–128,8) |
| CPU Tetragon (mcore) | 0,2 | **79,1** (78,3–88,6) | 78,4 (78,1–84,1) | 84,2 (80,1–85,6) |
| RAM Tetragon (MiB) | 12 | **434,6** (428–436) | 433,7 (431–447) | 436,8 (435–444) |
| CPU ứng dụng boutique (mcore) | 68,1 (67,8–75,8) | 86,7 (85,0–97,6) | 90,3 (89,4–92,2) | 93,9 (90,5–95,0) |
| RAM ứng dụng boutique (MiB) | 358,5 | 358,1 | **430,1** (420–439) | 438,0 (428–439) |
| CPU sidecar istio-proxy (mcore) | 0 | 0 | **7,6** (7,5–7,6) | 7,8 (7,5–7,9) |
| istiod CPU / RAM | — | — | 2,8 mcore / 39,7 MiB | 2,9 / 39,5 |
| CPU máy CP (%) | 6,7 | 6,7 | 6,8 | **13,6** (13,5–14,1) |
| RAM máy CP (MiB) | 1.685 | 1.694 | 1.720 | 1.789 |
| RAM worker w1 / w2 (MiB) | 1.839 / 1.710 | 2.044 / 1.915 | 2.075 / 1.991 | 2.080 / 2.006 |

### Đọc bảng thế nào

- **Tetragon (C0 → C1)** là chi phí rõ nhất, cả hai khoảng không chồng nhau:
  - agent tốn ~79 mcore (≈ 0,08 core) và ~422 MiB; mỗi worker tốn thêm ~205 MiB RAM, tức ~5 % RAM của VM 4 GB;
  - CPU của chính ứng dụng tăng ~19 mcore (68 → 87). Lý do: hook eBPF chạy *bên trong* syscall của ứng dụng, nên kernel tính phần đó vào CPU của ứng dụng;
  - p95 tăng ~37 ms (57 → 94 ms), p50 tăng ~5 ms. Ví dụ: một trang trước đây 95 % yêu cầu xong trong 57 ms, nay là 94 ms.
- **Mesh (C1 → C2)** nhẹ vì chỉ 2 service có sidecar: thêm ~7,6 mcore ở proxy, ~2,8 mcore ở istiod, ~72 MiB RAM cho 2 sidecar và ~40 MiB cho istiod. **Độ trễ p50/p95 không phân biệt được với C1.** Lượt `C2-rep1` có p99 = 1,3 s: chỉ một lượt, hai lượt còn lại 135–162 ms, nên đây là đuôi bất thường của một lượt, không phải xu hướng.
- **Responder (C2 → C3)** chạy trên CP: CPU máy CP tăng ~6,8 điểm % (≈ 0,27 core trên 4 vCPU), RAM CP +69 MiB. Chính tiến trình runner/`live_s2` chỉ dùng 13,6–14,4 s CPU trong 600 s đo (≈ 23 mcore); phần còn lại là các tiến trình `kubectl logs -f` kéo log Tetragon (~140.000 dòng/10 phút) và API server phục vụ luồng log đó. Độ trễ ứng dụng không phân biệt được với C2.

## 2. Khối D · Độ trễ phát hiện và phản ứng (S2 live, 10 ca)

Run `gd6-s2-20261210T115524Z-1692842`, điều kiện C1, 10 ca auto xen kẽ w1/w2, cleanup sạch. Lý do chạy ở C1: ở C2, STRICT mTLS chặn Pod tấn công ngay ở bước TLS nên không đo được NetworkPolicy.

| Đoạn thời gian | Trung vị | Min–max | Ý nghĩa |
|---|---|---|---|
| Tấn công → Tetragon ghi sự kiện | 0,68 ms | 0,57–1,08 ms | eBPF thấy gần như tức thì |
| Sự kiện → detector quyết định | 573 ms | 81–1.153 ms | chủ yếu là đường log Tetragon → `kubectl logs -f` → detector |
| … trong đó: nhận được → quyết định | 1,8 ms | 0,3–247 ms | bản thân rule rất nhanh |
| Quyết định → API server nhận NetworkPolicy | 431 ms | 409–444 ms | ghi policy + lease |
| **Sự kiện → policy có hiệu lực ở API** | **~1.005 ms** | 518–1.596 ms | tổng thời gian phản ứng |
| Tấn công → RPC tấn công đầu tiên thất bại | 2.006 ms | 2.003–2.010 ms | cận trên: tool tấn công gửi 1 RPC mỗi 2 s, nên RPC thứ 2 luôn thất bại |

- RPC tấn công: **290/300 bị chặn (96,7 %)**, mỗi ca lọt đúng 1 RPC đầu.
- Không ảnh hưởng hợp lệ: **300/300** `Charge` đúng danh tính và **180/180** lượt mua hàng thành công.
- So với GĐ6 (3 ca): GĐ6 sự kiện → quyết định 209–1.138 ms, quyết định → ACK 441–484 ms; GĐ7 nằm cùng khoảng, giờ có 10 ca.

Giới hạn: chỉ S2 có đường live. S1/S3/S4/S5 chỉ phát hiện được bằng R5/ancestry chạy offline; độ lệch thời gian của chúng lấy từ kết quả holdout GĐ5 đã đóng băng, không phải độ trễ live.

## 3. Khối B · Blast radius

Pod tấn công (SA `default`, không sidecar, ở w1) thử TCP tới 22 đích (11 Service × cổng thật + cổng 65000 đóng) và gọi `Charge` 3 lần. Mỗi trạng thái 3 lần lặp, cả 9 lượt `completed`, 3 lần lặp **giống hệt nhau**.

| Trạng thái | Service chạm được (TCP) | `Charge` | Ghi chú |
|---|---|---|---|
| B0 · không bảo vệ (C1) | **11/11** | 3/3 OK | đi khắp cửa hàng, lấy được tiền |
| B1 · chỉ mesh (C2) | 11/11 | **3/3 UNAVAILABLE** | két (payment) đã khoá, nhưng vẫn đi lại khắp nơi |
| B2 · cô lập tự động (C1) | **0/11** | 3/3 UNAVAILABLE | 14 đích bị từ chối, 8 timeout; trước khi cô lập 1/30 RPC kích hoạt lọt |
| Sau khi gỡ cô lập (B2) | 11/11 | — | Pod hoạt động lại bình thường |

Cổng 65000 đóng không kết nối được ở mọi trạng thái (0/11), chứng tỏ công cụ không đếm nhầm.

Đọc kết quả: mesh bảo vệ **đúng một tài sản** (API `Charge`) nhưng không giới hạn phạm vi di chuyển; cô lập NetworkPolicy giảm phạm vi từ 11 xuống 0 service. Hai lớp bổ sung cho nhau, đúng tinh thần Zero Trust “nhiều lớp”.

Giới hạn: actor không có sidecar nên B1 chứng minh tác dụng của **STRICT mTLS**; phân quyền theo ServiceAccount (ALLOW) đã được GĐ6 kiểm bằng caller có mesh và không đo lại ở đây.

## 4. Phát hiện mới: rule S2 báo nhầm khi có Istio

Trong C3, `live_s2` chạy chế độ **watch** (chỉ ghi, không chặn) trên traffic bình thường của Locust. Kết quả ở cả 3 lượt:

| Lượt | Quyết định “vi phạm” trong 10 phút đo | Toàn bộ thời gian chạy |
|---|---|---|
| C3-rep1 | 803 | 1.212 |
| C3-rep2 | 828 | 1.231 |
| C3-rep3 | 821 | 1.236 |

**Tất cả** đều cùng một nguồn: Pod `paymentservice`, binary `/usr/local/bin/pilot-agent` (~78 %) và `/usr/local/bin/envoy`, kết nối tới chính `paymentservice`. Đây là sidecar Istio tự kiểm tra sức khỏe và chuyển tiếp traffic vào ứng dụng. Rule S2 chỉ cho checkout gọi payment, nên khi sidecar của payment kết nối vào payment, rule coi là “ServiceAccount payment gọi payment” và báo vi phạm.

Ý nghĩa:
- Đây là **dương tính giả** (~82 lần/phút), không phải tấn công.
- Không có hành động nào vì đang ở watch, và Pod ứng dụng chưa opt-in cô lập. Nhưng nếu bật auto cho payment khi có mesh, hệ thống sẽ **tự cô lập chính payment**.
- Nguyên nhân gốc trùng với giới hạn đã biết: rule và R5 được xây trên dữ liệu **không có mesh**. GĐ6 chạy auto NP khi không có sidecar, nên không gặp.
- Theo quy tắc của đề tài, **không sửa rule hay ngưỡng** trong GĐ7. Hướng sửa cho phiên bản sau: loại trừ tiến trình sidecar (`pilot-agent`, `envoy`, UID 1337) hoặc traffic tự gọi chính mình, rồi đánh giá lại trên holdout.

Bằng chứng: [results-c3-watch-decisions.json](results-c3-watch-decisions.json).

## 5. Lượt lỗi và sửa đổi protocol (giữ nguyên, không xoá)

| Lượt | Trạng thái | Nguyên nhân |
|---|---|---|
| `gd7-perf-C2-pilot1` | failed (pilot) | đếm cả Pod Locust vào Pod ứng dụng → sửa trước khi đóng băng |
| `gd7-blast-B1-pilot1` | failed (pilot) | thiếu thư mục `actor-setup` → sửa trước khi đóng băng |
| `gd7-perf-C3-rep2-1796879183842944533` | **failed** | đọc log Tetragon qua kubelet bị treo > 60 s → **v1.1** thử lại 3 lần |
| `gd7-perf-C1-rep2-1796895930034890657` | **failed** | log container vừa bị rotate, đếm được 0 sự kiện ở w2 trong khi Prometheus ghi 58–80 sự kiện/s → **v1.2** dùng bộ đếm Prometheus |

Cả hai lỗi chính thức đều ở **bước kiểm tra trước khi đo**, không chạm phần đo. Tetragon không restart; dọn dẹp sạch. Mỗi lượt chạy lại là lượt mới với mã băm riêng. Kết quả cuối dùng 12 lượt `completed` (3 × 4 điều kiện): 4 lượt rep1 chạy bằng mã v1, các lượt sau chạy bằng v1.1/v1.2. Manifest: [v1](protocol-v1-manifest.json), [v1.1](protocol-v1.1-manifest.json), [v1.2](protocol-v1.2-manifest.json).

Trạng thái lab sau batch: **C2** (Tetragon bật, mesh + 2 guard của run `gd7-cond-*`), không NetworkPolicy, 11/11 Pod Ready.

## 6. Giới hạn của kết quả

1. Mỗi điều kiện chỉ 3 lượt và tải nhẹ (2,2 request/s), nên chỉ phân biệt được chênh lệch lớn (Tetragon), không kết luận được chênh lệch nhỏ (mesh, responder) về độ trễ.
2. CPU/RAM là trung bình theo Prometheus (bước 15 s) trong 10 phút đo, không phải đỉnh.
3. Lab 3 VM nhỏ, 1 control plane: số tuyệt đối không áp dụng thẳng cho cluster production.
4. Độ trễ cross-node mang theo sai lệch đồng hồ giữa các node (đã giới hạn riêng trong `latency_d.py`).
5. Mức tải 30 users (L2) chưa chạy.

## 7. Bằng chứng

- Hiệu năng: [results-perf.json](results-perf.json), bảng tự sinh [RESULTS-PERF.md](RESULTS-PERF.md)
- Khối D: [results-latency-d.json](results-latency-d.json)
- Khối B: [results-blast.json](results-blast.json)
- Báo nhầm khi có mesh: [results-c3-watch-decisions.json](results-c3-watch-decisions.json)
- Toàn bộ thư mục run nằm trên lab-cp ở `~/Testbed_Online_Boutique/runs/gd7-*` và `gd6-s2-20261210T115524Z-1692842`.
