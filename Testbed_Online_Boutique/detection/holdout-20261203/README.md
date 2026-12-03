# Kiểm chứng v2.1 bằng đợt dữ liệu mới ngày 03/12/2026

Được người dùng yêu cầu thực thi sau khi chốt baseline v2.1. Đợt này thu mới toàn bộ 24 case: S0–S5 mỗi loại ba lượt và sáu đối chứng ghép cặp S4/S5. Không kế thừa case cũ, không huấn luyện hoặc chọn lại ngưỡng. Đây là kiểm chứng theo thời gian trên cùng lab và các họ kịch bản đã biết; không gọi là phát hiện loại tấn công chưa từng thấy.

## Đầu vào và đầu ra

Đầu vào là cluster Online Boutique/Tetragon hiện có, runner đã qua hậu kiểm, policy v2.1 và ngưỡng R5 đã khóa. [frozen.json](frozen.json) ghi hash code, model và kết quả lịch sử trước khi thu. [Protocol thu mới](../../experiments/repeat-protocol-v3.json) ghi thứ tự và tham số toàn bộ case trước khi chạy.

Đầu ra cần có: 24 run mới với raw/normalized/receipt/snapshot và archive có checksum; hậu kiểm từng case và sáu cặp; dataset đánh giá riêng; cảnh báo, điểm số từng họ/run và báo cáo giới hạn của baseline cố định. Run lỗi vẫn giữ lại, không tự chạy bù hoặc loại để làm điểm đẹp hơn.

## Cấu hình đã chốt

- Ba vòng, actor w1/w2/w1; Locust nền ở w1. Phân bố actor chưa cân bằng và được giữ để so sánh với đợt trước.
- Seed lịch 20261203; seed Locust instrument theo từng vòng, không bảo đảm request đồng thời giống nhau hoàn toàn.
- S0: warm-up 400 giây, đo 900 giây, 10 người dùng ảo.
- S1–S5 và đối chứng: warm-up 400 giây, pre/recovery 120 giây. S2 30 lời gọi; S3 ba vòng; S4 mục tiêu 10 RPS trong 90 giây, concurrency 4; S5 60 upload dữ liệu giả 64 KiB.
- Dự kiến khoảng 5–6 giờ thu và hậu kiểm, có thể lâu hơn do đóng gói/xác minh. Theo dõi trạng thái thật, không lấy thời gian ước tính làm bằng chứng đã xong.

## Rào chắn và điều kiện hoàn tất

Coordinator dùng khóa ngăn chạy trùng, kiểm hash source, Ready/pressure, UID/image/restart của Pod, Tetragon, policy và disk. Nó dừng khi môi trường lệch; không tự retry. Mỗi run đã xác minh được nén và kiểm lại SHA256 từng thành viên trước khi giải phóng bản plain trùng nội dung. Giữ archive và metadata làm bằng chứng gốc.

Chỉ gọi thu thành công khi batch completed, đủ 24 case mới, cohort-review passed, sáu cặp khớp và cleanup cuối đạt. Sau đó mới chuẩn bị canonical/R5 và chấm baseline. Điểm high/notice, native event/window/incident được tách rõ; unknown không đổi thành normal. Không dùng kết quả mới để chọn ngưỡng rồi vẫn gọi đó là đánh giá cố định.

## Theo dõi trên lab-cp

```bash
cd ~/Testbed_Online_Boutique
sudo systemctl status boutique-holdout-20261203-v1 --no-pager
sudo journalctl -u boutique-holdout-20261203-v1 -n 25 --no-pager
```

Không bật thêm loadgenerator hoặc chạy runner khác trong thời gian batch hoạt động. Nếu cần dừng có cleanup:

```bash
sudo systemctl stop boutique-holdout-20261203-v1
```

Lệnh này thực sự dừng batch. Thoát màn hình xem journal không dừng thí nghiệm. Không khởi động lại unit đã lỗi để che lần thất bại; phải giữ dữ liệu và lập bản tiếp nối rõ ràng nếu cần.
