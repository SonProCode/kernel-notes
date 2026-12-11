# Kernel Notes

Blog tiếng Việt về Kubernetes, Zero Trust, di chuyển ngang và eBPF. Gồm học liệu nền tảng, các giai đoạn lab thực tế và một trang tra cứu nguồn.

**Tiếp tục ở phiên mới:** đọc [bản bàn giao GĐ1–GĐ6](BAN_GIAO_GD1_GD6.md) và dùng [đoạn mở đầu để copy](BAT_DAU_PHIEN_MOI.md). Bản bàn giao chốt bối cảnh 07/12/2026, phân biệt kết quả lịch sử với NP v4/API v5 đã hậu kiểm mới nhất.

**GĐ7 (10/12/2026):** đã chạy đánh giá ở tải 10 và 30 users theo [protocol v1.3](Testbed_Online_Boutique/evaluation/PROTOCOL-GD7.md). [Kết quả GĐ7](Testbed_Online_Boutique/evaluation/RESULTS-GD7.md): cô lập tự động giảm blast radius 11/11 → 0/11 service, phản ứng ~1 s, chặn 96,7 % RPC tấn công; Tetragon tốn ~79 mcore (10 users) đến ~219 mcore (30 users), ~422 MiB, và tăng p95 từ ~37 ms lên ~105 ms; phát hiện rule S2 báo nhầm từ sidecar Istio.

[Đọc Tuần 3 trên GitHub Pages](https://sonprocode.github.io/kernel-notes/#tuan-3)

## Chỉnh sửa bài

Các bài nằm trong `content/`. Chạy `python -m pip install -r requirements.txt` rồi `python build.py` để tạo lại trang HTML. Dùng `python -m http.server 8000` để xem tại localhost. Commit cả Markdown nguồn và HTML đã tạo. GitHub Pages phục vụ file tĩnh từ thư mục gốc nhánh main.

Trang lưu tiến độ trên trình duyệt. Hai ảnh trong `assets/` là minh họa tạo bằng ImageGen cho blog này.

## Ảnh minh họa

- `hero.webp` — khối máy chủ kính xanh, góc nhìn 3/4, đường mạch đồng trên nền rừng tối, phong cách bìa tạp chí kỹ thuật.
- `runtime.webp` — ảnh macro vi mạch graphite, đường tín hiệu xanh bạc hà và hổ phách, nền rừng tối.

## Hướng dẫn lab và kết quả thực nghiệm

Repo lưu blog, học liệu, tài liệu nguồn và các file triển khai thực tế.

- [Hướng dẫn dựng Kubernetes và Online Boutique](Testbed_Online_Boutique/README.md)
- [Prometheus, Grafana và baseline S0](Testbed_Online_Boutique/monitoring/README.md)
- [GĐ3 và script Tetragon](Testbed_Online_Boutique/telemetry/README.md)
- [Kế hoạch GĐ4 và thiết kế dữ liệu S1–S5](Testbed_Online_Boutique/experiments/README.md)
- [Danh mục kết quả và cách mở log](Testbed_Online_Boutique/runs/README.md)
- [Tổng kiểm tra S0–S5 và đối chứng pilot](Testbed_Online_Boutique/experiments/S0-S5-REVIEW.md)
- [Lịch đo lặp 24 lượt và cách theo dõi trên VM](Testbed_Online_Boutique/experiments/REPEATS.md)
- [Hậu kiểm batch bị dừng và hướng dẫn tái hiện](Testbed_Online_Boutique/experiments/REPEATS-RECOVERY.md)
- [Kết quả cuối: 24/24 case S0–S5 và sáu cặp đối chứng](Testbed_Online_Boutique/experiments/REPEATS-FINAL.md)
- [Học liệu tuần 1–2](HocLieu_Tuan1_Tuan2/)
- [Học liệu tuần 3](HocLieu_Tuan3/)
- [Tài liệu tham khảo và bản PDF](TaiLieu_Tuan1_Tuan2/)

Bản tổng hợp được đưa lên ngày 18/11/2026, giờ Việt Nam. Log chứa địa chỉ nội bộ và tên Pod của lab. File SHA256SUMS.txt trong thư mục testbed ghi mã kiểm tra của từng file thuộc testbed.

## Lab trên website

- [Dựng cụm K3s trên ba VM](https://sonprocode.github.io/kernel-notes/13-lab-k3s-thuc-te.html)
- [Prometheus, Grafana và tải S0](https://sonprocode.github.io/kernel-notes/14-prometheus-grafana-s0.html)
- [Thu log Tetragon trên hai worker](https://sonprocode.github.io/kernel-notes/15-tetragon-thu-telemetry.html)
- [Kết quả baseline thực tế](https://sonprocode.github.io/kernel-notes/16-ket-qua-baseline.html)
- [GĐ4 và tiến độ pilot](https://sonprocode.github.io/kernel-notes/17-gd4-thuc-nghiem.html)
- [Bắt đầu sử dụng S1, S2, S3](https://sonprocode.github.io/kernel-notes/20-huong-dan-s1-s2-s3.html)
- [S1 thăm dò Service và cổng](https://sonprocode.github.io/kernel-notes/21-s1-quet-service.html)
- [S4 tải nội bộ và đo tác động](https://sonprocode.github.io/kernel-notes/22-s4-tai-noi-bo.html)
- [S3 runtime abuse và hướng dẫn double check](https://sonprocode.github.io/kernel-notes/19-s3-runtime-abuse.html)
- [S2 và hướng dẫn double check](https://sonprocode.github.io/kernel-notes/18-s2-goi-api-trai-luong.html)

Các trang lab được build trực tiếp từ README trong thư mục Testbed_Online_Boutique để cập nhật hướng dẫn và kết quả khi chạy lại python build.py.

- [S5 gửi dữ liệu giả và đối chiếu ba nguồn bằng chứng](https://sonprocode.github.io/kernel-notes/23-s5-gui-du-lieu-gia.html)
- [S0–S5, kết quả hậu kiểm và đối chứng](https://sonprocode.github.io/kernel-notes/24-soat-xet-s0-s5-doi-chung.html)
- [Đo lặp S0–S5](https://sonprocode.github.io/kernel-notes/25-do-lap-s0-s5.html)
- [GĐ5: chuẩn bị dữ liệu và tự kiểm một mẫu](https://sonprocode.github.io/kernel-notes/26-gd5-chuan-bi-du-lieu.html)
- [Căn cứ nghiên cứu để chọn cửa sổ](https://sonprocode.github.io/kernel-notes/27-nghien-cuu-cua-so.html)
- [GĐ5: baseline luật phát hiện và kết quả test](https://sonprocode.github.io/kernel-notes/28-gd5-luat-phat-hien.html)
- [Detector v2: danh tính, ngữ cảnh và kiểm tra hồi quy](https://sonprocode.github.io/kernel-notes/29-detector-v2-identity.html)
- [Detector v2.1: hậu kiểm và sửa lỗi v2](https://sonprocode.github.io/kernel-notes/30-detector-v21-hau-kiem.html)
- [Kiểm chứng v2.1 trên 24 case mới](https://sonprocode.github.io/kernel-notes/31-kiem-chung-du-lieu-moi.html)
- [GĐ6: tự động cô lập S2, mTLS/API và hướng dẫn tái hiện](https://sonprocode.github.io/kernel-notes/32-gd6-chan-va-co-lap.html)

Pipeline GĐ5 ở `Testbed_Online_Boutique/data-prep/`. Dataset đầy đủ được phát hành qua [GitHub Release GĐ5](https://github.com/SonProCode/kernel-notes/releases/tag/gd5-data-v1-20261130), kèm SHA-256; repository giữ mã, báo cáo và preview nhẹ trong `data-prep/published/`. Dữ liệu GĐ4 lịch sử được bảo toàn. Phần chuẩn bị chưa huấn luyện/chấm điểm detector.

GĐ6 ở [mitigation/](Testbed_Online_Boutique/mitigation/README.md): đã có pilot NetworkPolicy 9 ca, mTLS/phân quyền API 3 vòng, kiểm guard/TTL và auditor độc lập. Giữ đủ lượt lỗi, nguồn code lúc đo và giới hạn hội tụ. Benchmark đầy đủ thuộc GĐ7; responder live hiện chỉ nối rule danh tính S2.
