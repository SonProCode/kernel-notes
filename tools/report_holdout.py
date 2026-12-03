"""Render a truthful snapshot of one finite holdout job for GitHub Pages."""
from datetime import datetime,timezone
import hashlib,json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1];F=ROOT/'Testbed_Online_Boutique/detection/holdout-20261203'


def read(name):
    p=F/name
    return json.loads(p.read_text(encoding='utf-8')) if p.exists() else None


def render():
    status=read('status.json') or {};launch=read('launch.json') or {};summary=read('results-v21/summary.json')
    audit=read('result-audit.json');data=read('data-audit.json');release=read('release.json');pipeline=read('pipeline-status.json') or {}
    complete=bool(audit and audit.get('passed') and data and data.get('passed') and summary)
    if complete:
        path=F/'results-v21/SHA256SUMS'
        complete=audit['result_checksum_manifest_sha256']==hashlib.sha256(path.read_bytes()).hexdigest()
    title='Kiểm chứng v2.1 bằng dữ liệu mới'
    lines=['# '+title,'',f'Bản cập nhật lúc **{datetime.now(timezone.utc).isoformat()}** theo đồng hồ Windows quan sát. Đây là ảnh chụp trạng thái, không phải dashboard trực tiếp.','']
    if pipeline.get('status')=='failed':lines+=['**Một bước xử lý đã dừng để kiểm tra: '+pipeline.get('error','xem pipeline-status.json')+'. Giữ dữ liệu và kết quả đã tạo; không tự chạy lại thí nghiệm.**','']
    elif complete:lines+=['**Đã hoàn tất thu mới, chuẩn bị dữ liệu và hậu kiểm kết quả detector.**','']
    elif status.get('terminal') and status.get('status')!='completed':lines+=['**Đợt thu đã dừng: '+status.get('status','unknown')+'. Không công bố điểm detector như kết quả đã xác minh.**','']
    else:lines+=['**Đang thực hiện đợt kiểm chứng mới. Chưa có kết quả hiệu quả detector cuối cùng.**','']
    lines += [f"Đã thu và đóng gói **{status.get('completed',0)}/{status.get('planned',24)} case**. Case được coordinator ghi gần nhất: `{status.get('current_case','chưa xác nhận')}`.",
              f"Heartbeat từ VM (UTC): `{status.get('heartbeat_vm_utc','chưa có')}`. Trạng thái batch: `{status.get('status','chưa đọc được')}`.",'',
              '## Mục đích của đợt này','',
              'Baseline v2.1 đã được chốt. Bước này đưa nó qua dữ liệu thu sau thời điểm đóng băng, giữ nguyên luật, danh sách binary đã học và ngưỡng R5. Toàn bộ 24 case được chạy mới; không nhập lượt lịch sử vào test và không chọn lại ngưỡng theo kết quả mới. Đây là kiểm chứng theo thời gian trên cùng lab/các họ kịch bản đã biết, chưa phải kiểm tra một loại tấn công hoàn toàn mới.','',
              'Lịch và hợp đồng đánh giá đã được [đăng ký trước khi thu](https://github.com/SonProCode/kernel-notes/commit/ac89ea9). [Protocol 24 case](../../experiments/repeat-protocol-v3.json) và [hash baseline](frozen.json) giữ căn cứ đối chiếu.','',
              '## Từ dữ liệu đến kết quả','',
              '| Bước | Điều kiện cần |','| --- | --- |',
              '| Thu mới | S0–S5 mỗi loại ba lượt, sáu đối chứng S4/S5; warm-up và thời lượng giữ như protocol |',
              '| Xác minh dữ liệu gốc | Verifier từng run, sáu cặp, checksum archive và cleanup cuối cùng đều đạt |',
              '| Chuẩn hóa | Dùng lại builder đã khóa; toàn bộ run thuộc holdout; không tính baseline train mới |',
              '| Hậu kiểm feature | Tính lại toàn bộ 25 feature bằng cách độc lập; kiểm raw/normalized/canonical và nhãn riêng |',
              '| Chấm detector | Chạy predictor v2.1 và R5-max-x1 nguyên trạng, lưu kết quả đầu tiên |',
              '| Hậu kiểm kết quả | Tự tính lý do từng cảnh báo, điểm số, incident, cửa sổ và mẫu số theo từng run |','',
              'S0 là traffic mua hàng bình thường. S1 thử đích/cổng; S2 gọi payment trái luồng; S3 shell/công cụ mạng/token; S4 tải phụ nhẹ; S5 gửi payload giả tới endpoint lab. Đối chứng S4/S5 giữ cấu hình tương ứng nhưng không bật thao tác can thiệp. Không có hành vi tấn công ra hệ thống bên ngoài lab.','',
              '## Cách đọc điểm số','',
              'Sự kiện kernel, cửa sổ R5 và incident là ba đơn vị khác nhau. Một run được phát hiện khi có ít nhất một TP ở nhánh high hoặc R5; điều đó không có nghĩa mọi sự kiện attack đều được tìm thấy. Notice vẫn báo riêng, vì shell hoặc công cụ mạng có thể là quản trị hợp lệ. Unknown được giữ và không đưa vào mẫu số normal/attack.','']
    if complete:
        def pct(v):return 'không có mẫu số' if v is None else f'{v*100:.2f}%'
        lines += ['## Kết quả đã qua hậu kiểm','',f"Có tín hiệu TP ở **{summary['attack_runs_hit']}/{summary['attack_runs_total']} run attack** theo quy tắc high OR R5 đã chốt.",'',
                  '| Nhánh / đơn vị | TP | FN | FP | TN | Recall | FPR |','| --- | ---: | ---: | ---: | ---: | ---: | ---: |']
        for key,label in [('high_events','High / sự kiện'),('notice_events','Notice / sự kiện'),('r5_windows','R5 / cửa sổ')]:
            m=summary[key];lines.append(f"| {label} | {m['tp']} | {m['fn']} | {m['fp']} | {m['tn']} | {pct(m['recall'])} | {pct(m['fpr'])} |")
        lines += ['',f"Tham chiếu đã kiểm **{audit['native_decisions_verified']:,} quyết định sự kiện** và **{audit['r5_windows_verified']:,} cửa sổ R5**. Cửa sổ chồng lấn có phụ thuộc; FPR chỉ áp dụng cho các cửa sổ có sự kiện đủ điều kiện, không phải toàn bộ thời gian vận hành.",'',
                  '[Kết quả từng run/họ](results-v21/summary.json) · [Hậu kiểm detector](result-audit.json) · [Hậu kiểm dữ liệu/feature](data-audit.json).','']
    lines += ['## Tự kiểm tra và tái hiện','',
              '[README từng bước](README.md) giải thích input/output, cấu hình, theo dõi systemd và cách dừng. [Biên bản khởi chạy](launch.json), [preflight cluster](preflight.json), [đồng hồ/disk các VM](node-preflight.json), [bằng chứng lượt đầu có log](first-capture.json) và [trạng thái được đọc gần nhất](status.json) được giữ riêng.','',
              'Cả ba VM báo NTP đã đồng bộ. Khi preflight, đồng hồ VM đi trước Windows quan sát khoảng 143 giây. Timeline/nhãn thực nghiệm dùng giờ VM; không chỉnh đồng hồ giữa lúc thu. Ba VM clone đang có cùng SSH host public key; khóa SSH này không được dùng để suy ra danh tính workload. Danh tính detector dựa trên Pod UID và metadata Kubernetes.','',
              'Dự kiến 5–6 giờ thu và hậu kiểm, có thể lâu hơn do xác minh/đóng gói. Chỉ kết luận hoàn tất khi trạng thái và các gate thật sự đạt, không dựa vào thời gian đã chờ. Nếu một lượt lỗi, giữ dữ liệu và dừng; không tự chạy bù để làm đẹp kết quả.','']
    if release and release.get('status')=='published':
        lines += ['## Tải toàn bộ bằng chứng','',f"[GitHub Release chứa raw archive và dataset chuẩn hóa]({release['release_url']}). Gói có SHA-256 `{release['sha256']}`. [Manifest phát hành](release.json) ghi kích thước và checksum do GitHub xác nhận.",'']
    else:lines += ['Raw archive và canonical/Parquet sẽ được phát hành bằng GitHub Release sau khi hoàn tất. Chúng được tách khỏi cây website để giữ dung lượng GitHub Pages; hiện chưa có gói kết quả cuối được xác nhận.','']
    (F/'RESULTS.md').write_text('\n'.join(lines).rstrip()+'\n',encoding='utf-8')


if __name__=='__main__':render()
