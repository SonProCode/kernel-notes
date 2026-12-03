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

## Xử lý sau khi thu xong

Chạy trên máy Windows phân tích, từ thư mục repo. Chỉ thực hiện sau khi đã tải và kiểm checksum, batch/cohort-review đều đạt. Các helper mới dùng lại builder và replay đã khóa; không sửa code predictor/model lịch sử. Toàn bộ run mới có split `holdout`, không tạo train/validation hoặc thống kê train mới.

```powershell
python Testbed_Online_Boutique/detection/holdout_pipeline.py verify-freeze
python Testbed_Online_Boutique/detection/holdout_pipeline.py prepare --batch Testbed_Online_Boutique/runs/batch-repeats-20261203T100225Z-417585
python Testbed_Online_Boutique/detection/holdout_data_audit.py
python Testbed_Online_Boutique/detection/holdout_pipeline.py evaluate
python Testbed_Online_Boutique/detection/holdout_result_audit.py
```

Đầu ra chuẩn hóa ở `Testbed_Online_Boutique/derived/gd5-holdout-20261203`, được giữ ngoài Git vì lớn. Kết quả đầu tiên ở `results-v21/` trong thư mục tài liệu này. Chọn đường dẫn mới nếu một lần phân tích dở dang cần sửa; không ghi đè kết quả đầu tiên. Gate dữ liệu độc lập phải khớp checksum input trước khi scorer được chạy. Gate kết quả tự dựng lại metadata và lý do cảnh báo, tính lại ma trận điểm, phân nhóm incident và alert R5; không gọi predictor để tự xác nhận đáp án.

[analysis-code-freeze.json](analysis-code-freeze.json) chốt hash helper trong thời gian thu, trước khi xem điểm mới. [setup-tests.json](setup-tests.json) và [glue-smoke.json](glue-smoke.json) là kiểm tra công cụ trên fixture/run lịch sử, không phải kết quả holdout mới. [pipeline-status.json](pipeline-status.json) là trạng thái bộ xử lý hữu hạn trên Windows.

Hai helper hữu hạn hỗ trợ phiên đang chạy: `tools/holdout_transfer.py --wait --export` quan sát đúng một batch, tải khi đã kết thúc và kiểm checksum; mật khẩu chỉ nhận qua stdin và giữ trong bộ nhớ. `tools/finish_holdout.py --publish` chờ bản tải đã xác minh rồi chạy năm bước trên, đóng gói và xuất bản. Không helper nào khởi chạy lại attack, tự đổi ngưỡng hay tự bỏ run lỗi. Không chạy thêm một bản helper trùng khi phiên này đang hoạt động.

Raw archive và canonical/Parquet được đóng gói vào GitHub Release; repo/website giữ metadata, script, hướng dẫn và điểm số nhẹ. Bộ gói có chỉ mục SHA256 từng thành viên, được đọc lại để xác minh trước khi upload; digest do GitHub trả về phải khớp. Cách lưu này tránh tăng cây GitHub Pages vượt giới hạn dung lượng. Sau khi tải và giải nén gói vào repo, các đường dẫn `runs/` và `derived/` dùng lại được như trên.

Đồng hồ của ba VM ở preflight đi trước Windows quan sát khoảng 143 giây; cả ba VM báo NTP synchronized. Không chỉnh đồng hồ giữa lúc thu. Timeline, nhãn và khoảng đánh giá dùng đồng hồ VM; thời điểm quan sát/xuất bản ghi rõ lấy từ Windows. Các VM clone hiện có cùng SSH host public key; không dùng khóa SSH này làm danh tính node/workload trong detector.
