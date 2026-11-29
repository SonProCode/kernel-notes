"""Render evidence-backed preparation results. Does not inspect detector scores."""
from pathlib import Path
from collections import Counter, defaultdict
import hashlib
import json
import sys

import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
PREP = ROOT / 'Testbed_Online_Boutique/data-prep'
DATA = ROOT / 'Testbed_Online_Boutique/derived/gd5-prep-v1'


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def number(value):
    return f'{value:,}'.replace(',', '.')


def main():
    quality = read(DATA / 'reports/quality-report.json')
    if not quality['passed'] or not quality['full_cohort']:
        raise ValueError('Full cohort not passed')
    manifest = read(DATA / 'dataset-manifest.json')
    registry = read(DATA / 'run-registry.json')
    reports = [read(DATA / 'reports/runs' / (c['run_id'] + '.json')) for c in registry]
    summary = {cfg: {'labels': Counter(), 'by_split': Counter(), 'common_support_rows': 0, 'mixed_label_rows': 0, 'omitted_empty_grid_points': 0} for cfg in ['T10', 'R5', 'R10', 'R30']}
    coverage, source_schemas = Counter(), Counter()
    qa = Counter()
    for c, r in zip(registry, reports):
        coverage.update(r['coverage'])
        source_schemas.update(r['source_schemas'])
        for cfg, values in r['windows'].items():
            s = summary[cfg]
            s['labels'].update(values['labels'])
            s['by_split'][c['split']] += values['rows']
            s['common_support_rows'] += sum(values['common_support_labels'].values())
            s['mixed_label_rows'] += values['mixed_label_rows']
            s['omitted_empty_grid_points'] += values['omitted_empty_grid_points']
        examples = read(DATA / 'previews' / (c['run_id'] + '.json'))
        for e in examples['windows']:
            if not e['independent_naive_replay_passed']:
                raise ValueError('QA example did not pass')
            qa[c['family'] + '/' + c['variant'] + '/' + e['label']] += 1
    repro = read(PREP / '_delivery/reproducibility-check.json')
    if not repro['passed']:
        raise ValueError('Reproduction did not pass')
    inspection = read(PREP / '_delivery/inspect-s3-check.json')
    policy_audit = read(PREP / '_delivery/policy-spec-audit.json')
    if not policy_audit['all_policies_same_spec_across_24_runs']:
        raise ValueError('Tracing policy coverage differs across runs')
    allowlist = read(DATA / 'feature-allowlist.json')['primary']
    missing_by_schema_config = {}
    for c, r in zip(registry, reports):
        schema_key = '+'.join(sorted(r['source_schemas']))
        for cfg in summary:
            key = schema_key + '/' + cfg
            item = missing_by_schema_config.setdefault(key, {'rows': 0, 'nulls': {k: 0 for k in allowlist}})
            path = DATA / f'windows/{cfg}/{c["split"]}/{c["run_id"]}.parquet'
            for batch in pq.ParquetFile(path).iter_batches(columns=allowlist):
                item['rows'] += batch.num_rows
                for i, name in enumerate(allowlist):
                    item['nulls'][name] += batch.column(i).null_count
    result = {'main_run_count': 24, 'main_events_all_phases': manifest['event_count'], 'main_event_labels': quality['labels'], 'source_schemas': source_schemas,
              'feature_coverage': coverage, 'windows': summary, 'qa_sampled_windows_by_family_variant_label': qa,
              'qa_independent_replays': sum(r['qa_windows_independently_replayed'] for r in reports),
              'qa_boundary_examples': sum(r['qa_boundary_windows'] for r in reports),
              'unit_tests': {'command': 'python -m unittest -v test_prepare.py', 'tests': 14, 'failures': 0, 'errors': 0,
                             'evidence_note': 'Observed successful console run immediately before full build; command available for independent rerun'},
              'reproducibility': repro, 'read_only_inspection': inspection, 'quality_report': quality,
              'policy_spec_audit': policy_audit, 'feature_nulls_by_source_schema_config': missing_by_schema_config}
    coverage_report = {'event_fields': coverage, 'source_schemas': source_schemas, 'feature_nulls_by_source_schema_config': missing_by_schema_config,
                       'policy_spec_audit': policy_audit, 'raw_only_events': quality['raw_only_events'],
                       'idle_coverage': 'Event-bearing windows only; silent Pods/time are not added to the denominator'}
    (DATA / 'reports/coverage-report.json').write_text(json.dumps(coverage_report, ensure_ascii=False, sort_keys=True, indent=2) + '\n', encoding='utf-8')
    audit_lines = ['# Hậu kiểm nhãn và cửa sổ GĐ5', '',
      'Nhãn gốc được bảo toàn từ normalized v4/v5/v6 của cohort GĐ4 đã hậu kiểm. Đây là kiểm tra giữ nhãn/ghép raw/đếm lại cửa sổ, không phải một lần gán nhãn độc lập mới cho toàn bộ ground truth.', '',
      'Toàn bộ raw references, loại event, thời gian, Pod UID, binary và exec identity được đối chiếu; toàn bộ hàng window được kiểm đếm tổng normal/attack/unknown, thứ tự ưu tiên nhãn và giới hạn feature.', '',
      'Lấy tối đa 10 ví dụ cho mỗi run/config/nhãn bằng reservoir sampling seed cố định; ít hơn thì lấy toàn bộ. Bổ sung ví dụ có nhiều phase. Mỗi ví dụ được đếm lại bằng truy vấn sự kiện trong [start,end), độc lập với deque tổng hợp. Không điều chỉnh nhãn hoặc ngưỡng dựa vào các ví dụ test.', '',
      '| Họ / biến thể / nhãn | Window đã replay độc lập |', '| --- | ---: |']
    audit_lines += [f'| {key} | {value} |' for key, value in sorted(qa.items())]
    audit_lines += ['', 'Các ví dụ, sample_id, khoảng UTC, nhãn hỗn hợp, raw reference đầu/cuối và feature nằm trong previews/<run>.json. Raw references đầu/cuối chỉ là điểm truy vết, không được hiểu là toàn bộ sự kiện trong window. inspect_sample.py có thể đọc lại đầy đủ canonical và nhãn để kiểm một mẫu.', '',
      'Unknown không chuyển sang normal; không lấy lịch attack làm nhãn cho toàn bộ Pod nền; feature vẫn tính từ tất cả nhãn quan sát. Nhãn lịch sử trượt có thể kéo dài sau hành vi cuối cùng. Không suy window recall từ tỷ lệ operation có log và không suy độ trễ live từ dữ liệu offline.']
    (DATA / 'reports/label-audit.md').write_text('\n'.join(audit_lines) + '\n', encoding='utf-8')
    finalization_path = DATA / 'reports/finalization-provenance.json'
    original_checksum = read(finalization_path)['original_core_checksum_manifest_sha256'] if finalization_path.exists() else hashlib.sha256((DATA / 'SHA256SUMS').read_bytes()).hexdigest()
    finalization_path.write_text(json.dumps({'stage': 'Additive documentation/coverage finalization after core build; event and feature files unchanged',
        'report_tool_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), 'original_core_checksum_manifest_sha256': original_checksum,
        'additional_checks': ['feature null counts by schema/config', 'policy spec equality across 24 runs', 'sample replay coverage', 'one-case deterministic rebuild']},indent=2) + '\n', encoding='utf-8')
    # Extend the delivery manifest to include the additive reports.
    checksum_rows = []
    for path in sorted(DATA.rglob('*')):
        if not path.is_file() or '_work' in path.parts or path.name == 'SHA256SUMS':
            continue
        h = hashlib.sha256()
        with path.open('rb') as f:
            for block in iter(lambda: f.read(1024 * 1024), b''):
                h.update(block)
        checksum_rows.append(h.hexdigest() + '  ' + path.relative_to(DATA).as_posix())
    (DATA / 'SHA256SUMS').write_text('\n'.join(checksum_rows) + '\n', encoding='utf-8')
    published = PREP / 'published'
    published.mkdir(exist_ok=True)
    (published / 'acceptance-review.json').write_text(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2) + '\n', encoding='utf-8')
    lines = ['# Kết quả chuẩn bị dữ liệu GĐ5', '',
      'Ngày 30/11/2026, giờ Việt Nam. **Đã chuẩn bị và kiểm tra bộ chính đủ 24 case.** Đây là nghiệm thu dữ liệu dẫn xuất, chưa phải nghiệm thu detector hoặc kết quả phòng chống tấn công.', '',
      '## Những gì đã làm', '',
      f'- Chuẩn hóa đủ **{number(manifest["event_count"])} sự kiện**; normal {number(quality["labels"]["normal"])}, attack {number(quality["labels"]["attack"])}, unknown {number(quality["labels"]["unknown"])}. Không đổi nhãn lịch sử.',
      '- Khóa registry 24 case, gồm năm lượt kế thừa/19 lượt mới và sáu cặp S4/S5. Chia train/validation/test theo vòng, mỗi tập tám run.',
      f'- Bổ sung **{number(coverage["bytes_enriched_from_raw"])}** giá trị bytes_requested từ raw cho schema cũ; độ phủ byte trên tcp_send sau chuẩn hóa: {number(coverage["tcp_send_bytes_present"])}/{number(coverage["tcp_send_total"])}.',
      '- Tạo canonical/ground truth riêng, 25 feature primary và hai cột cạnh khai báo ở exploratory. Cạnh của nguồn không xác định không bị tự coi là trái phép.',
      '- Kiểm hash archive/member, tất cả raw reference, count/schema/nhãn, policy/mapping/capture health và loss/export counters; kiểm input nguồn không đổi sau xử lý. Raw-only hỗ trợ bị bỏ khỏi normalized: **0**.',
      '', '## Số hàng đặc trưng thực tế', '',
      '| Cấu hình | Tổng hàng | normal | attack | unknown | train | validation | test |',
      '| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |']
    for cfg, s in summary.items():
        lines.append(f'| {cfg} | {number(sum(s["labels"].values()))} | {number(s["labels"]["normal"])} | {number(s["labels"]["attack"])} | {number(s["labels"]["unknown"])} | {number(s["by_split"]["train"])} | {number(s["by_split"]["validation"])} | {number(s["by_split"]["test"])} |')
    common = {cfg: s['common_support_rows'] for cfg, s in summary.items()}
    if len(set(common.values())) != 1:
        raise ValueError('Common support counts differ')
    lines += ['', f'Có **{number(next(iter(common.values())))}** mốc Pod/thời gian chung ở mỗi cấu hình để đối chiếu trên cùng support. Nhãn vẫn có thể khác do lịch sử dài/ngắn khác nhau. Số hàng attack tăng theo W không phải recall cao hơn; một event có thể tham gia nhiều cửa sổ.', '',
      f'Khoảng đánh giá có **{number(coverage["evaluation_events"])} sự kiện duy nhất** đủ pha. Các sự kiện setup/warm-up/finalize vẫn ở canonical. Không cộng event_memberships của cửa sổ trượt thành tổng sự kiện duy nhất.', '',
      'Không tạo window idle toàn 0 khi chưa đủ bằng chứng. Các mốc không có event trong lưới của Pod đã quan sát được có thống kê riêng trong report; không dùng chúng để tăng mẫu normal hoặc mẫu số FPR.', '',
      '## Bằng chứng kiểm tra', '',
      f'- Kiểm cấu trúc/allowlist/nhãn/đếm trên toàn bộ {number(sum(manifest["window_counts"].values()))} hàng thuộc bốn cấu hình.',
      f'- **{number(result["qa_independent_replays"])} window** lấy mẫu bằng seed cố định được replay độc lập bằng cách đếm trực tiếp sự kiện; có **{number(result["qa_boundary_examples"])} ví dụ biên pha**. Định danh và raw reference nằm trong preview.',
      '- 14 kiểm thử cho biên nanosecond, [start,end), không lấy tương lai, unknown, missing/zero, IP-mapped IPv6, IP+cổng, file hook, enrichment và chống đưa nhãn/ID vào feature đã qua.',
      '- Dựng lại riêng case S3 r1 cùng code/config/môi trường: **15/15 file có SHA-256 giống nhau**, gồm canonical, nhãn, feature/exploratory Parquet và preview. Chưa lặp lại toàn bộ 24 case lần hai.',
      f'- RAM peak được ghi nhận: **{quality["rss_peak_sampled_mib"]:.2f} MiB**, dưới mục tiêu 1 GiB. Tổng thời gian pipeline chính: **{quality["elapsed_seconds"]:.1f} giây**; không bao gồm nghiên cứu, viết code/tài liệu, đóng gói và upload.',
      '', '## Một mẫu đọc được', '',
      'Lệnh inspect_sample với S3 r1/R10/attack đã tự đếm lại một mẫu gồm **9 sự kiện: 4 attack và 5 unknown**, có 5 exec, 2 exit, 1 TCP attempt và 1 TCP send; tổng byte yêu cầu gửi là 85. Feature vẫn dùng cả chín sự kiện, không chỉ lấy bốn dòng attack. Đây là kiểm dữ liệu, không phải một lần detector phát hiện thành công.', '',
      '## Tập phụ trợ và giới hạn', '',
      '- Bộ quản trị hợp lệ đã biết gồm 10.435 sự kiện (normal 5.931, unknown 4.504), ngoài cả ba split chính. Có kiểm lại canonical/window và hướng dẫn mở mẫu normal. Không dùng để fit hoặc chọn ngưỡng.',
      '- Pilot quản trị cũ thiếu report hash lúc thu; hash member của tập phụ được tính mới trên staging copy và ghi rõ posthoc. Không thêm bằng chứng ngược vào run gốc.',
      '- Chưa có mô hình, cảnh báo hoặc điểm detector trên test. Baseline chỉ là thống kê train-normal, chưa lựa chọn W/S/ngưỡng.',
      '- File/syscall/L7 không quan sát toàn bộ; actor tạm và số lượt ít; split w1/w2/w1; summary cả cohort đã được xem. Không suy rộng thành khả năng phát hiện mọi tấn công production.',
      '', '## Tải và double check', '',
      '[Gói dataset đầy đủ trên GitHub Release](https://github.com/SonProCode/kernel-notes/releases/tag/gd5-data-v1-20261130) có canonical, nhãn, Parquet, preview, báo cáo và checksum cho bộ chính/bộ phụ riêng. [Manifest phát hành và SHA-256](published/release-manifest.json) ghi trạng thái xuất bản thực.', '',
      '[Báo cáo nghiệm thu máy đọc được](published/acceptance-review.json) · [Quality report](published/gd5-prep-v1/reports/quality-report.json) · [Registry](published/gd5-prep-v1/run-registry.json) · [Danh mục feature](published/gd5-prep-v1/feature-catalog.md).', '',
      'Dùng hướng dẫn ở README để tải, kiểm hash, validate và inspect một mẫu. Bước tiếp theo là xây luật theo sự kiện và luật thống kê, sau đó mới chọn cấu hình bằng train/validation.']
    (PREP / 'RESULTS.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(json.dumps({'prepared_runs':24, 'windows':manifest['window_counts'], 'qa_replayed':result['qa_independent_replays'], 'peak_mib':quality['rss_peak_sampled_mib']},ensure_ascii=False))


if __name__ == '__main__':
    main()
