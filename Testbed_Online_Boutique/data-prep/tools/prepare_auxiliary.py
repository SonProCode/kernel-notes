"""Prepare the previously seen authorized-admin challenge outside all main splits."""
from pathlib import Path
import argparse
from collections import Counter
import json
import shutil
import sys
import tarfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import prepare as p


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--output', type=Path, default=p.LAB / 'derived/gd5-admin-known-20261130')
    args = ap.parse_args()
    out = args.output.resolve()
    p.check(not out.exists(), 'Use a fresh auxiliary output path')
    protocol = p.yaml.safe_load((p.HERE / 'preparation-protocol.yaml').read_text(encoding='utf-8'))
    run = p.LAB / 'runs' / protocol['auxiliary_admin_run']
    manifest = p.read_json(run / 'manifest.json')
    p.check(manifest['normal_admin']['enabled'] and manifest['scenario_id'] == 'S0' and manifest['status'] == 'completed', 'Not the authorized admin source')
    inputs = {q.name: p.sha(q) for q in sorted(run.iterdir()) if q.is_file()}
    out.mkdir(parents=True)
    case = {'case_id': 'auxiliary-admin-known', 'run_id': run.name, 'family': 'S0-admin-known', 'variant': 'known_authorized_admin', 'split': 'auxiliary', 'round': None}
    p.write_json(out / 'run-registry.json', [case])
    p.write_json(out / 'input-checksums.json', inputs)
    provenance = {'core_pipeline': p.source_hash(), 'helper_sha256': p.sha(Path(__file__)), 'test_is_blind': False, 'fit_allowed': False, 'main_cohort_member': False,
                  'original_run_path': run.relative_to(p.LAB).as_posix(), 'legacy_historical_integrity_report_present': (run / 'archive-integrity.json').exists()}
    p.write_json(out / 'pipeline-provenance.json', provenance)
    memory = p.Memory(protocol['peak_rss_limit_mib'])
    if (run / 'archive-integrity.json').exists():
        report = p.process_run(case, out, protocol, memory)
    else:
        # Old pilot has no historical integrity report. Make a NEW staging copy;
        # never invent or write an integrity report into the historical run.
        staging = out / '_legacy_staging'
        p.check(staging.resolve().parent == out, 'Unsafe staging path')
        stage_run = staging / 'runs' / run.name
        stage_run.mkdir(parents=True)
        for source in run.iterdir():
            if source.is_file():
                shutil.copyfile(source, stage_run / source.name)
        (staging / 'experiments').mkdir()
        shutil.copyfile(p.LAB / 'experiments/expected-communications.csv', staging / 'experiments/expected-communications.csv')
        members = {}
        with tarfile.open(run / 'dataset.tar.gz', 'r|gz') as archive:
            for member in archive:
                if not member.isfile():
                    continue
                h = p.hashlib.sha256()
                f = archive.extractfile(member)
                for block in iter(lambda: f.read(1024 * 1024), b''):
                    h.update(block)
                members[member.name] = h.hexdigest()
        p.write_json(stage_run / 'archive-integrity.json', {'verified_member_sha256': members, 'created_posthoc_for_legacy_auxiliary': True})
        p.write_json(out / 'posthoc-member-checksums.json', {'timing': 'computed during GD5 preparation, not historical collection', 'archive_sha256': inputs['dataset.tar.gz'], 'members': members})
        original_lab = p.LAB
        try:
            p.LAB = staging
            report = p.process_run(case, out, protocol, memory)
        finally:
            p.LAB = original_lab
        report['historical_member_hashes_verified'] = False
        report['posthoc_member_hashes_verified'] = True
        report['legacy_limitation'] = 'Original auxiliary pilot has no historical archive-integrity.json; posthoc hashes are not collection-time attestation'
        p.write_json(out / 'reports/runs' / (run.name + '.json'), report)
        p.check(staging.resolve().parent == out, 'Unsafe staging cleanup')
        shutil.rmtree(staging)
    p.check(not report['labels'].get('attack') and not report['raw_only_events'], 'Unexpected auxiliary attack/raw-only evidence')
    p.check(all(p.sha(run / name) == digest for name, digest in inputs.items()), 'Auxiliary historical input changed')
    p.write_json(out / 'dataset-manifest.json', {'status': 'prepared_auxiliary_only', 'run_id': run.name, 'main_cohort_member': False, 'used_for_training': False, 'used_for_threshold_selection': False,
                 'independent_blind_evaluation': False, 'events': sum(report['events'].values()), 'labels': report['labels'], 'windows': report['windows'], 'source_archive_sha256': inputs['dataset.tar.gz']})
    (out / 'README.md').write_text('''# Tập quản trị hợp lệ đã biết

Một run bổ sung đã được xem trong quá trình phát triển; không thuộc 24 case chính, không làm train/validation/test và không dùng chọn ngưỡng. Mô phỏng operator được phép kiểm tra frontend health endpoint bằng shell/Python. Đây không phải đối chứng bao quát mọi công cụ quản trị, quét cổng hoặc đọc file hợp lệ.

Pilot cũ không có archive-integrity.json lịch sử. Hash member được tính mới trên một staging copy trong bước chuẩn bị, có provenance posthoc-member-checksums.json; không coi là bằng chứng hash tại thời điểm thu. Không thêm/sửa file nào ở run gốc.

Giữ nguyên nhãn lịch sử và khoảng pre_attack/measurement/recovery. Unknown vẫn giữ riêng. R30 có thể có rất ít mẫu vì run ngắn; không nới mép cửa sổ để ép đủ mẫu. Các window ở windows/<config>/auxiliary/, nhãn ở ground-truth/windows/<config>/auxiliary/. Có thể dùng inspect_sample.py với --dataset trỏ tới thư mục này và --label normal/unknown.
''', encoding='utf-8')
    files = [q for q in sorted(out.rglob('*')) if q.is_file() and '_work' not in q.parts]
    (out / 'SHA256SUMS').write_text(''.join(f'{p.sha(q)}  {q.relative_to(out).as_posix()}\n' for q in files), encoding='utf-8')
    print(p.js(p.read_json(out / 'dataset-manifest.json')))


if __name__ == '__main__':
    main()
