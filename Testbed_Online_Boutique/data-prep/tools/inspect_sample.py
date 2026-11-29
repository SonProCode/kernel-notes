"""Read-only sample viewer. Joins evidence by identity; never trains a detector."""
import argparse
from collections import Counter
import gzip
import itertools
import json
from pathlib import Path
import sys

import pyarrow.parquet as pq


def main():
    lab = Path(__file__).resolve().parents[2]
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--dataset', type=Path, default=lab / 'derived/gd5-prep-v1')
    ap.add_argument('--run', required=True)
    ap.add_argument('--config', default='R10', choices=('T10', 'R5', 'R10', 'R30'))
    ap.add_argument('--sample-id')
    ap.add_argument('--label', choices=('normal', 'attack', 'unknown'), default='attack')
    ap.add_argument('--limit', type=int, default=8)
    args = ap.parse_args()
    root = args.dataset.resolve()
    registry = json.loads((root / 'run-registry.json').read_text(encoding='utf-8'))
    case = next((r for r in registry if r['run_id'] == args.run), None)
    if case is None:
        ap.error('Run is not in the locked registry')
    stem = f'{args.config}/{case["split"]}/{args.run}.parquet'
    truth = pq.read_table(root / 'ground-truth/windows' / stem).to_pylist()
    selected = next((g for g in truth if g['sample_id'] == args.sample_id), None) if args.sample_id else next((g for g in truth if g['label'] == args.label), None)
    if selected is None:
        ap.error('No matching sample. Try --label normal/unknown or another run/config')
    row = next(r for b in pq.ParquetFile(root / 'windows' / stem).iter_batches() for r in b.to_pylist() if r['sample_id'] == selected['sample_id'])
    output = {'case': case, 'sample': row, 'ground_truth': selected, 'events_preview': []}
    labels, kinds = Counter(), Counter()
    bytes_sum, missing, matched = 0, 0, 0
    with gzip.open(root / f'canonical/{args.run}.ndjson.gz', 'rt', encoding='utf-8') as cf, gzip.open(root / f'ground-truth/events/{args.run}.ndjson.gz', 'rt', encoding='utf-8') as gf:
        for cl, gl in itertools.zip_longest(cf, gf):
            if cl is None or gl is None:
                raise ValueError('Event sidecars have different lengths')
            c, g = json.loads(cl), json.loads(gl)
            if (c['normalized_line'], c['raw_file'], c['raw_line']) != (g['normalized_line'], g['raw_file'], g['raw_line']):
                raise ValueError('Event sidecar identity mismatch')
            if c['pod_uid'] != row['pod_uid'] or not row['start_ns'] <= c['timestamp_ns'] < row['end_ns']:
                continue
            matched += 1
            labels[g['label']] += 1
            kinds[c['event_type']] += 1
            if c['event_type'] == 'tcp_send':
                if c['bytes_requested'] is None:
                    missing += 1
                else:
                    bytes_sum += c['bytes_requested']
            if len(output['events_preview']) < args.limit:
                output['events_preview'].append({'event': c, 'ground_truth': g})
    if matched != row['event_count']:
        raise ValueError('Event count does not reproduce')
    if any(labels[k] != selected[f'{k}_events'] for k in ('normal', 'attack', 'unknown')):
        raise ValueError('Label counts do not reproduce')
    expected_bytes = None if missing else bytes_sum
    if expected_bytes != row['bytes_requested_sum']:
        raise ValueError('Byte feature does not reproduce')
    output['independent_checks'] = {'passed': True, 'events': matched, 'labels': labels, 'event_types': kinds,
                                    'bytes_requested_sum': expected_bytes, 'preview_is_truncated': matched > args.limit}
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    main()
