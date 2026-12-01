# GĐ5: chuẩn bị dữ liệu từ log đến đầu vào detector

Triển khai theo kế hoạch được duyệt ngày **30/11/2026, giờ Việt Nam**. Phần này xử lý offline dữ liệu GĐ4 trên máy phân tích. Không cần SSH, không cài thêm agent, không chạy lại attack và không đổi cluster.

## 1. Bạn đang làm bước gì?

Hãy tưởng tượng log gốc là một tập hóa đơn: từng dòng ghi lại một hoạt động kernel. Trước khi viết luật hoặc phân tích bất thường, mình cần biết mỗi dòng nói về hoạt động nào, có đủ thông tin không, nguồn ở đâu và nhãn được xác nhận thế nào.

Pipeline tạo hai loại đầu vào bổ trợ nhau:

1. **Sự kiện chuẩn hóa:** vẫn là từng hoạt động riêng lẻ. Sau này có thể kiểm tra một lần exec hay một lần chạm file ngay khi sự kiện đến, nếu luật và ngữ cảnh quyền cho phép kết luận.
2. **Đặc trưng theo lịch sử:** một hàng tổng hợp hoạt động của một Pod trong một khoảng thời gian. Sau này dùng để kiểm tra một hành vi tích lũy, chẳng hạn thử nhiều cổng hoặc tăng lượng yêu cầu gửi.

Ở bước này **chưa có detector**, chưa chọn ngưỡng, chưa train ML và chưa công bố precision/recall hay độ trễ phát hiện.

## 2. Đầu vào và những gì được bảo toàn

Danh sách chính khóa theo batch `batch-repeats-20261128T035224Z-2912209`: 24 case, gồm S0–S5 mỗi loại ba lượt và sáu đối chứng S4/S5. Năm case kế thừa từ batch trước; 19 case chạy mới.

Mỗi run dùng:

- `dataset.tar.gz`: raw Tetragon, normalized lịch sử và source snapshot.
- `manifest.json`, `timeline.ndjson`, `quality.json`, `archive-integrity.json`.
- Snapshot Pod/Service/EndpointSlice, node, policy, agent và metrics.
- Receipt và các file hướng dẫn lịch sử được giữ làm bằng chứng nhãn; không trở thành feature.

Pipeline kiểm SHA-256 của archive theo batch, đối chiếu hash các member theo integrity report cũ, rồi kiểm lại hash input khi kết thúc. Không sửa normalized, receipt hay nhãn lịch sử.

Đếm kỳ vọng trên toàn bộ pha: **3.085.301 dòng**, gồm normal 1.274.208, attack 6.038, unknown 1.805.055. Đây là số sự kiện kernel, không phải số HTTP request hoặc số lần tấn công.

Pilot, failed/interrupted, S0 cũ và run quản trị hợp lệ nằm ngoài 24 case. Danh sách được ghi vào `quarantine/excluded-runs.json`. Run quản trị đã biết được chuẩn bị thành bộ phụ trợ riêng bằng `tools/prepare_auxiliary.py`; không dùng làm train/validation/test chính hoặc chọn ngưỡng. Pilot cũ thiếu integrity report lịch sử nên chỉ có hash tính mới khi chuẩn bị, ghi rõ giới hạn đó.

## 3. Cách cửa sổ hoạt động

`W` là độ dài lịch sử, `S` là bước cập nhật. Mỗi hàng thuộc **một run và một Pod UID**, không gộp hai Pod khác nhau chỉ vì chúng có cùng tên service.

| Cấu hình | W | S | Ví dụ |
| --- | ---: | ---: | --- |
| T10 | 10 giây | 10 giây | Tính tại giây 10, 20, 30… |
| R5 | 5 giây | 1 giây | Mỗi giây xem lại 5 giây vừa qua |
| R10 | 10 giây | 1 giây | Mỗi giây xem lại 10 giây vừa qua |
| R30 | 30 giây | 1 giây | Mỗi giây xem lại 30 giây vừa qua |

Ví dụ R10 tại 12:00:20 xem `[12:00:10, 12:00:20)`: gồm sự kiện đúng đầu trái, không gồm sự kiện đúng đầu phải. Một sự kiện lúc 12:00:20 sẽ vào lần cập nhật sau. Dùng UTC và số nguyên nanosecond để không làm tròn nhầm tại biên.

Không xuất cửa sổ chưa đủ lịch sử hoặc vượt khoảng đánh giá. S0 nghiệp vụ chỉ dùng measurement; các kịch bản/đối chứng dùng từ pre_attack tới hết recovery. Setup, warm-up và finalize còn trong canonical để truy vết.

**Chỉ xuất cửa sổ có sự kiện.** Nếu không thấy event, v1 chưa tạo hàng toàn 0 hoặc mặc định normal: còn cần bằng chứng về Pod/capture trong đúng khoảng đó. Số mốc lưới không xuất được ghi trong report, trên các Pod đã có sự kiện trong khoảng đánh giá. Pod hoàn toàn im lặng không được tự thêm vào mẫu số. FPR sau này phải ghi rõ phạm vi này.

`common_support` ở bảng nhãn chọn giao thực tế của **cùng Pod và cùng mốc thời gian** giữa bốn cấu hình, sau khi đủ 30 giây lịch sử, trên lưới 10 giây. Có cùng mốc vẫn có thể khác nhãn vì độ dài lịch sử khác nhau. Khi so detector, cần thêm mức lượt tấn công/sự kiện và độ trễ; không chỉ so số cửa sổ attack.

## 4. Nhãn khác feature thế nào?

Một window có 20 sự kiện normal, hai attack và ba unknown:

- Feature tính từ **đủ 25 sự kiện**, không bỏ phần nền hoặc unknown để làm attack nổi bật.
- Nhãn lịch sử là attack vì có bằng chứng attack trong khoảng đó.
- Các số normal/attack/unknown nằm ở bảng nhãn riêng.

Nếu không có attack nhưng có unknown thì giữ unknown. Không có attack và tất cả sự kiện normal mới gán normal. Nhãn attack của lịch sử không khẳng định một hành vi attack mới vừa xảy ra tại mốc cập nhật.

X (đầu vào detector) chỉ gồm 25 cột trong `feature-allowlist.json -> primary`. Các cột sample/run/Pod/time chỉ để ghép và truy vết, không đưa nguyên bảng Parquet vào model.

Không dùng scenario, phase, receipt, tên actor, operation ID, source schema, label hay evidence làm X. Canonical còn giữ arguments và tên Pod để truy vết; **không đưa nguyên canonical vào ML** vì những trường đó có thể chứa dấu vết của script.

## 5. Chuẩn hóa và giới hạn quan sát

- Mỗi normalized row khớp đúng một raw_file/raw_line duy nhất; kiểm lại loại event, thời gian, Pod UID, binary, exec identity và socket.
- Schema 4/5 thiếu byte gửi được bổ sung từ đối số `tcp_sendmsg` trong raw. Giá trị thiếu giữ null; không lấy payload receipt thay thế.
- `tcp_attempt_count` là số lần thử tại entry hook, không phải số kết nối thành công hoặc số request.
- `bytes_requested_sum` là lượng byte yêu cầu gửi, không chứng minh byte đã đến receiver.
- Đích Service chỉ ánh xạ khi **IP và cổng** khớp ClusterIP hoặc EndpointSlice. Chiều trả lời về cổng client tạm không bị suy thành lời gọi Service ngược.
- Địa chỉ node lab được phân loại riêng. `other` không đồng nghĩa Internet.
- Cặp Service/EndpointSlice trước và sau phải ổn định. Không dùng snapshot sau để tự đoán mapping mới cho sự kiện cũ.
- File chỉ có ở hook/đường dẫn policy đã cài. Một file permission event không đồng nghĩa đã đọc thành công nội dung file.
- Source role của actor tạm không có căn cứ để giả làm frontend/checkout. Hai cột cạnh khai báo nằm ở `exploratory/edges`, ngoài allowlist chính. Không coi “không biết source role” là vi phạm quyền.
- Raw event hỗ trợ nhưng normalized không chứa sẽ vào quarantine với nhãn unknown. Nếu có, bộ dữ liệu mang trạng thái cần review thay vì tự nghiệm thu feature liên quan.

Canonical giữ thứ tự normalized gốc, có thể không theo timestamp toàn cục. Khi tính window, pipeline sắp theo run/Pod/timestamp bằng SQLite trên đĩa. Giữ thứ tự ổn định khi timestamp bằng nhau. Replay sự kiện sau này cũng phải xử lý thứ tự này và chính sách log đến muộn của hệ thống live.

## 6. Chia train, validation, test

| Tập | Vòng | Số run | Mục đích |
| --- | --- | ---: | --- |
| train | 1 | 8 | Chuẩn bị baseline normal |
| validation | 2 | 8 | Sau này lựa chọn W/S/ngưỡng |
| test | 3 | 8 | Đánh giá sau khi chốt detector |

Sáu cặp đối chứng S4/S5 ở cùng split. Không random-split các dòng cửa sổ vì cửa sổ gần nhau có thể dùng chung sự kiện.

`baseline/train-normal-statistics.json` chỉ chứa min/median/p95/p99/max từ **normal của train**, cho từng cấu hình. Đây là thống kê mô tả, chưa phải ngưỡng cảnh báo.

Rounds w1/w2/w1 chưa cân bằng node, một phần lượt kế thừa batch cũ và tóm tắt cohort đã được xem trước; vì thế không gọi test là blind test. Chỉ có ba lượt/kịch bản, không coi hàng nghìn cửa sổ chồng lấn là hàng nghìn lần thực nghiệm độc lập.

## 7. Chạy trên Windows

Chạy trong PowerShell của **máy phân tích**, từ thư mục có `data-prep/` và `runs/`:

```powershell
cd D:\DoAnThacSi\kernel-notes\Testbed_Online_Boutique
python -m pip install -r data-prep/requirements.txt
python -m unittest discover -s data-prep -p test_prepare.py -v
```

Nếu muốn dùng **bộ đã xử lý sẵn**, xem [GitHub Release của GĐ5](https://github.com/SonProCode/kernel-notes/releases/tag/gd5-data-v1-20261130), tải gói và kiểm hash theo [manifest phát hành](published/release-manifest.json):

```powershell
New-Item -ItemType Directory -Force data-prep/_delivery | Out-Null
Invoke-WebRequest 'https://github.com/SonProCode/kernel-notes/releases/download/gd5-data-v1-20261130/gd5-data-20261130-v1.tar.gz' -OutFile data-prep/_delivery/gd5-data-20261130-v1.tar.gz
$gd5ExpectedHash = (Get-Content data-prep/published/release-manifest.json -Raw | ConvertFrom-Json).sha256
$gd5ActualHash = (Get-FileHash data-prep/_delivery/gd5-data-20261130-v1.tar.gz -Algorithm SHA256).Hash.ToLowerInvariant()
if ($gd5ActualHash -ne $gd5ExpectedHash) { throw 'Hash khong khop, dung giai nen' }
if ((Test-Path derived/gd5-prep-v1) -or (Test-Path derived/gd5-admin-known-20261130)) { throw 'Da co ket qua cu; khong ghi de' }
New-Item -ItemType Directory -Force derived | Out-Null
tar -xzf data-prep/_delivery/gd5-data-20261130-v1.tar.gz -C derived
python data-prep/prepare.py validate --output derived/gd5-prep-v1
```

Gói đầy đủ chứa `gd5-prep-v1/` và `gd5-admin-known-20261130/`, mỗi bộ có checksum riêng. Canonical, nhãn sự kiện và Parquet nằm trong Release. Bản `data-prep/published/` trên GitHub chỉ là metadata/report/preview nhẹ để đọc nhanh; chưa đủ để validate dataset.

Chỉ kiểm tra danh sách/split/hash trước, tạo một thư mục audit mới:

```powershell
python data-prep/prepare.py audit --output derived/gd5-audit-new
```

Chạy lại **toàn bộ** pipeline bằng output mới để không ghi đè lịch sử:

```powershell
python data-prep/prepare.py build --output derived/gd5-reproduction-01
```

Đọc kết quả bộ đã chuẩn bị:

```powershell
python data-prep/prepare.py validate --output derived/gd5-prep-v1
Get-Content derived/gd5-prep-v1/dataset-manifest.json
Get-Content derived/gd5-prep-v1/reports/quality-report.json
```

Tái lập riêng tập quản trị hợp lệ đã biết, dùng output mới:

```powershell
python data-prep/tools/prepare_auxiliary.py --output derived/gd5-admin-known-reproduction-01
```

Tập này không tăng cohort chính lên 25 và không được dùng làm blind test.

Lỗi “Output exists” nghĩa là pipeline đang bảo vệ kết quả cũ. Dùng tên mới như reproduction-02; không xóa raw/run cũ để chạy lại.

**Biết đã chạy xong chưa:** terminal cần kết thúc không lỗi; `dataset-manifest.json` của lần build đầy đủ phải có `status: prepared`, `run_count: 24`, và `reports/quality-report.json` có `passed: true`, `full_cohort: true`. Chỉ thấy thư mục output hoặc vài report run chưa có nghĩa là hoàn tất. Nếu dừng giữa chừng, giữ output đó để đọc lỗi và dùng một output mới khi chạy lại; không gọi kết quả một phần là dataset hoàn chỉnh.

Chạy smoke một case nếu chỉ muốn kiểm tra cài đặt:

```powershell
python data-prep/prepare.py build --case r1-s3-action --output derived/gd5-smoke-new
```

Output smoke không đủ 24 run và **không được nghiệm thu như bộ chính**. Lệnh validate đầy đủ dành cho output full cohort.

## 8. Chạy trên Linux/máy phân tích khác

Clone repo có đủ archive hoặc tải các artifact theo link/checksum đã công bố. Không chạy pipeline trên worker 4 GB đang phục vụ workload chỉ để tiện đường dẫn.

```bash
cd kernel-notes/Testbed_Online_Boutique
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r data-prep/requirements.txt
python -m unittest discover -s data-prep -p test_prepare.py -v
python data-prep/prepare.py build --output derived/gd5-reproduction-01
python data-prep/prepare.py validate --output derived/gd5-reproduction-01
```

Archive được đọc theo dòng; SQLite chỉ mục trên đĩa cho một run; sau khi kiểm xong mới xóa đúng scratch của run đó. Các bản input không được giải nén/ghi đè vào thư mục lịch sử. Mục tiêu RSS dưới 1 GiB được kiểm trong tiến trình, footprint thực tế nằm ở report. Môi trường Python/PyArrow và code hash được ghi lại để tái lập.

## 9. Tự đọc và kiểm lại một mẫu

Ví dụ mở một window attack S3:

```powershell
python data-prep/tools/inspect_sample.py --run s3-20261128T041858Z-2966962 --config R10 --label attack --limit 8
```

Lệnh tìm mẫu, ghép nhãn, đọc lại canonical và tự đếm số event/nhãn/byte trong đúng run/Pod/khoảng thời gian. `independent_checks.passed=true` nghĩa là các số đó tái lập được; không phải detector phát hiện thành công. Preview chỉ in tám sự kiện đầu; toàn bộ sự kiện đủ điều kiện vẫn được đếm.

Đổi `--label normal` hoặc `--label unknown` để xem ví dụ khác. Muốn xem đúng một hàng đã ghi trong preview:

```powershell
python data-prep/tools/inspect_sample.py --run RUN_ID --config R10 --sample-id SAMPLE_ID --limit 12
```

Thay RUN_ID/SAMPLE_ID bằng giá trị trong `previews/quick-start.json` hoặc preview của run. Mỗi event có `raw_file`, `raw_line` và `normalized_line`; archive gốc trong `runs/RUN_ID/dataset.tar.gz` chứa member raw tương ứng. Khi cần mở raw, chỉ giải nén sang thư mục làm việc mới, không sửa nguồn.

## 10. Kiểm tra chất lượng và kết quả cần đọc

### Hậu kiểm độc lập trước khi xây detector

`prepare.py validate` là kiểm tra cấu trúc và đếm cơ bản, chưa đủ để xác nhận mọi giá trị feature. Bộ hậu kiểm chặt hơn dưới đây **không import builder**: đọc lại raw/normalized trong archive nguồn, ghép canonical/nhãn, rồi dùng tìm kiếm nhị phân và tổng tích lũy NumPy để tính lại đủ 25 feature trên mọi hàng, kiểm cả mốc bị thiếu/thừa, nhãn lịch sử và baseline train-normal.

```powershell
python -m pip install -r data-prep/tools/requirements-audit.txt
python -m unittest discover -s data-prep/tools -p test_strict_audit.py -v
python data-prep/tools/strict_audit.py --report data-prep/published/strict-audit.json
```

Kiểm riêng tập quản trị hợp lệ đã biết (không thuộc ba split chính):

```powershell
python data-prep/tools/audit_auxiliary.py
```

Cần có đủ archive GĐ4 gốc ở `runs/` và dataset đầy đủ đã giải nén ở `derived/gd5-prep-v1/`. Lệnh chỉ đọc dữ liệu; tạo report riêng, không sửa bản phát hành v1. Có thể mất vài phút vì đọc lại toàn bộ sự kiện. Chỉ report `passed: true` sau khi lệnh kết thúc mới là kết quả hoàn tất; những dòng `n/24` là tiến độ.

Bộ hậu kiểm độc lập giữ dữ liệu của một run trong RAM để tính lại bằng cách khác, nên dùng RAM nhiều hơn pipeline xây dữ liệu. Con số peak 202 MiB trong báo cáo đợt xây v1 thuộc pipeline đó, không phải giới hạn RAM của bộ hậu kiểm mới. Chạy trên máy phân tích, không chạy trên worker đang phục vụ ứng dụng.

Bốn kiểm thử bổ sung có cả trường hợp cố ý sửa số byte, NaN, nhầm null với zero và sai chiều dài để bảo đảm bộ kiểm tra từ chối dữ liệu sai. Kết quả thực tế được ghi bổ sung ở cuối RESULTS.md và report máy đọc được. Hậu kiểm này kiểm tra tính đúng của dữ liệu/feature, không phải gán lại độc lập ý định attack từ đầu hoặc chấm detector.

Pipeline thực hiện:

1. Khóa 24 case/split/cặp và hash nguồn trước khi trích feature.
2. Đối soát toàn bộ raw reference, count/schema/nhãn với quality cũ và member hash với integrity cũ.
3. Kiểm trạng thái agent, stderr, policy, Service mapping và các counter loss/export trước/sau. Counter thay đổi/reset hoặc query thiếu làm dừng run; không coi mất quan sát là zero.
4. Tạo bốn cấu hình và ground truth riêng; kiểm cấu trúc/allowlist/đếm nhãn trên **mọi hàng**.
5. Dùng seed cố định lấy ví dụ theo nhãn và trường hợp qua biên pha; replay độc lập bằng cách đếm trực tiếp sự kiện trong khoảng. Preview ghi rõ số mẫu thực tế. Một nhóm ít hơn quota thì lấy hết, không tạo thêm mẫu.
6. Fit thống kê chỉ train-normal; kiểm lại input không đổi; lập checksum đầu ra.

Đọc `RESULTS.md` đi kèm mã nguồn để xem số liệu lần triển khai thực. Danh mục feature đầy đủ nằm trong artifact `feature-catalog.md`; hạn chế/mục đích dùng ở `DATASET-CARD.md`.

Kiểm checksum bằng Python nếu máy không có `sha256sum`:

```powershell
python -c "from pathlib import Path; import hashlib; r=Path('derived/gd5-prep-v1'); bad=[n for s in (r/'SHA256SUMS').read_text(encoding='utf-8').splitlines() for h,n in [s.split('  ',1)] if hashlib.sha256((r/n).read_bytes()).hexdigest()!=h]; print('bad=',bad); raise SystemExit(bool(bad))"
```

So tái lập bằng nội dung canonical, ground truth và Parquet cùng code/config/dependency. Gzip đặt mtime=0. Report thời gian/RAM hoặc phiên bản máy có thể khác nên không đòi hash của các report vận hành giống nhau. Không sửa report lịch sử để ép toàn bộ thư mục có cùng hash.

## 11. Tài liệu và bước tiếp theo

- [Kế hoạch đã thống nhất](../../plans/GD5-DATA-PREP-PLAN.md).
- [Nghiên cứu cửa sổ và nguồn bài báo](../../plans/research/GD5-WINDOW-LITERATURE.md).
- [Kết quả đo lặp GĐ4](../experiments/REPEATS-FINAL.md).
- [Protocol máy đọc được](preparation-protocol.yaml).
- [Mã chuẩn bị](prepare.py), [kiểm thử](test_prepare.py), [trình xem mẫu](tools/inspect_sample.py).

Sau khi nghiệm thu dataset mới xây luật theo sự kiện và luật thống kê. Sau đó dùng train/validation chọn cấu hình và ngưỡng, rồi mới đánh giá detector trên test. Cửa sổ 10 giây hiện là một ứng viên để đối chiếu, chưa được gọi là tối ưu.

Baseline detector v1 đã được xây và chấm test với cấu hình khóa trước khi chấm; xem [hướng dẫn và phạm vi detector](../detection/README.md). Dataset chuẩn bị v1 được giữ nguyên, kết quả detector nằm ở thư mục riêng.
