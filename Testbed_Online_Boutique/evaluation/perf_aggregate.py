"""Aggregate completed, non-pilot GD7 perf runs into one table (median, min-max).

  python3 evaluation/perf_aggregate.py --runs-root runs --out evaluation/results-perf.json --markdown evaluation/RESULTS-PERF.md
  python3 evaluation/perf_aggregate.py --users 30 --runs-root runs --out evaluation/results-perf-l2.json --markdown evaluation/RESULTS-PERF-L2.md

Failed and pilot runs are listed separately, never dropped silently.
"""
import argparse, json
from pathlib import Path
import perf_summary as ps

CONDS = ['C0', 'C1', 'C2', 'C3']
NODE = {'192.168.141.142': 'lab-cp', '192.168.141.143': 'lab-w1', '192.168.141.144': 'lab-w2'}


def node_values(means):
    out = {}
    for key, v in (means or {}).items():
        inst = dict(p.split('=', 1) for p in key.split(',') if '=' in p).get('instance', '')
        out[NODE.get(inst.split(':')[0], inst)] = v
    return out


def label_values(means, label):
    out = {}
    for key, v in (means or {}).items():
        out[dict(p.split('=', 1) for p in key.split(',') if '=' in p).get(label, key)] = v
    return out


def metrics(summary):
    r = summary.get('resources_mean', {})
    m = {'p50_ms': summary['p50_ms'], 'p95_ms': summary['p95_ms'], 'p99_ms': summary['p99_ms'],
         'checkout_p95_ms': summary['checkout']['p95_ms'], 'throughput_rps': summary['throughput_rps'],
         'failure_ratio': summary['failure_ratio']}
    for node, v in node_values(r.get('node_cpu_ratio')).items():
        m[f'cpu_{node}_pct'] = None if v is None else 100 * v
    for node, v in node_values(r.get('node_mem_used_bytes')).items():
        m[f'mem_{node}_mib'] = None if v is None else v / 2**20
    for ns, v in label_values(r.get('ns_cpu_cores'), 'namespace').items():
        m[f'cpu_ns_{ns}_mcores'] = None if v is None else 1000 * v
    for ns, v in label_values(r.get('ns_mem_bytes'), 'namespace').items():
        m[f'mem_ns_{ns}_mib'] = None if v is None else v / 2**20
    proxy = label_values(r.get('boutique_container_cpu_cores'), 'container').get('istio-proxy')
    m['cpu_istio_proxy_mcores'] = 0.0 if proxy is None else 1000 * proxy
    return m


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--runs-root', type=Path, required=True)
    ap.add_argument('--out', type=Path, required=True)
    ap.add_argument('--markdown', type=Path)
    ap.add_argument('--users', type=int, default=10, help='load level to aggregate: 10 (L1) or 30 (L2); other runs are skipped')
    a = ap.parse_args()
    good, excluded = {c: [] for c in CONDS}, []
    for st in sorted(a.runs_root.glob('gd7-perf-*/status.json')):
        s = json.loads(st.read_text())
        if s.get('users', 10) != a.users:
            continue
        summ = st.parent / 'summary.json'
        if s.get('pilot') or s.get('status') != 'completed' or not summ.exists():
            excluded.append({'run': s['run_id'], 'status': s.get('status'), 'pilot': s.get('pilot'), 'error': s.get('error')})
            continue
        good[s['condition']].append({'run': s['run_id'], 'label': s['label'], 'metrics': metrics(json.loads(summ.read_text()))})
    table = {}
    keys = sorted({k for runs in good.values() for r in runs for k in r['metrics']})
    for c in CONDS:
        table[c] = {k: ps.median_range([r['metrics'].get(k) for r in good[c]]) for k in keys}
    result = {'users': a.users, 'runs': good, 'excluded': excluded, 'table': table,
              'note': 'median and min-max over repetitions; overlapping ranges = not distinguishable'}
    a.out.write_text(json.dumps(result, indent=2) + '\n')
    if a.markdown:
        lines = ['| Chỉ số | ' + ' | '.join(CONDS) + ' |', '|---|' + '---|' * len(CONDS)]
        for k in keys:
            cells = []
            for c in CONDS:
                v = table[c][k]
                cells.append('—' if not v else f"{v['median']:.1f} ({v['min']:.1f}–{v['max']:.1f}, n={v['n']})")
            lines.append(f'| {k} | ' + ' | '.join(cells) + ' |')
        lines.append('')
        lines.append(f'Mức tải: {a.users} users. Lượt bị loại hoặc pilot: {len(excluded)}')
        a.markdown.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print(json.dumps({c: len(v) for c, v in good.items()}), 'excluded', len(excluded))


if __name__ == '__main__':
    main()
