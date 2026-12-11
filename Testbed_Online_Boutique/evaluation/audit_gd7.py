"""Independent read-only audit of every GD7 run (block P, B, D) on lab-cp.

  sudo python3 evaluation/audit_gd7.py --runs-root runs --out evaluation/audit-gd7.json

It does not import perf_summary/perf_aggregate: percentiles, windows and
condition checks are recomputed here from the raw files, so a bug in the
measuring code would show up as a mismatch. Read-only: no cluster access.
"""
import argparse, glob, json, math, os
from datetime import datetime
from pathlib import Path

EXPECTED = {  # what each condition must look like in before.json and after.json
    'C0': dict(agents=0, istiod=0, sidecars=False, guards=0),
    'C1': dict(agents=2, istiod=0, sidecars=False, guards=0),
    'C2': dict(agents=2, istiod=1, sidecars=True, guards=2),
}
EXPECTED['C3'] = EXPECTED['C2']


def load(p):
    with open(p) as f:
        return json.load(f)


def shape(o):
    side = [m.get('sidecar') for m in o.get('meshed', {}).values()]
    return dict(agents=o['tetragon']['agents_ready'], istiod=o['istiod']['ready'] if o.get('istiod') else 0,
                sidecars=bool(side) and all(side), guards=len(o.get('guards', [])))


def quiet(o):
    return (o['boutique_ready'] == o['boutique_pods'] == 11 and not o['networkpolicies']
            and not o['experiment_pods'] and o['loadgenerator_replicas'] == 0)


def rank(vals, p):
    s = sorted(vals)
    return s[max(0, math.ceil(p * len(s)) - 1)] if s else None


def epoch(v):
    return datetime.fromisoformat(v.replace('Z', '+00:00')).timestamp()


def close(a, b, tol=1e-6):
    return a is None and b is None or (a is not None and b is not None and abs(a - b) <= tol * max(1, abs(b)))


def audit_perf(d):
    st, sm = load(d / 'status.json'), load(d / 'summary.json')
    cond, issues, info = st['condition'], [], {}
    for name in ('before', 'after'):
        o = load(d / f'{name}.json')
        if shape(o) != EXPECTED[cond]:
            issues.append(f'{name}.json is {shape(o)}, expected {EXPECTED[cond]}')
        if not quiet(o):
            issues.append(f'{name}.json: lab not quiet (pods/netpol/experiment/loadgen)')
    tl = st['timeline']
    measure = (tl['measure_end'] - tl['measure_start']) / 1e9
    warm = (tl['measure_start'] - tl['warmup_start']) / 1e9
    if abs(measure - st['durations_s']['measure']) > 2:
        issues.append(f'measure window {measure:.1f}s')
    if warm < st['durations_s']['warmup'] - 1:
        issues.append(f'warm-up only {warm:.1f}s')
    reqs, meta = [], None
    for line in open(d / 'locust.log', errors='replace'):
        if 'S4REQ ' in line:
            reqs.append(json.loads(line.split('S4REQ ', 1)[1]))
        elif 'S4META ' in line:
            meta = json.loads(line.split('S4META ', 1)[1])
    if not meta or meta.get('random_seed') != st['seed'] != 42:
        issues.append(f'seed {meta and meta.get("random_seed")} != 42')
    a, b = tl['measure_start'] / 1e9, tl['measure_end'] / 1e9
    win = [r for r in reqs if a <= epoch(r['started']) < b]
    dur = [r['duration_ms'] for r in win]
    bad = sum(1 for r in win if r.get('error') or not r.get('status_code') or not 200 <= r['status_code'] < 400)
    mine = {'count': len(win), 'failures': bad, 'p50_ms': rank(dur, .5), 'p95_ms': rank(dur, .95), 'p99_ms': rank(dur, .99)}
    for k, v in mine.items():
        if not close(v, sm[k]):
            issues.append(f'{k}: recomputed {v} vs summary {sm[k]}')
    # Locust clock (w1) vs runner clock (CP): first request should follow 'spawned' closely
    first = min(epoch(r['started']) for r in reqs) if reqs else None
    info['first_request_minus_spawned_s'] = None if first is None else round(first - tl['spawned'] / 1e9, 3)
    info['requests_before_window'] = sum(1 for r in reqs if epoch(r['started']) < a)
    info['requests_after_window'] = sum(1 for r in reqs if epoch(r['started']) >= b)
    if info['requests_after_window'] == 0:
        issues.append('no requests after the window: load may have stopped early (clock skew?)')
    prom = load(d / 'prometheus.json')
    for q, r in prom.items():
        if 'error' in r:
            issues.append(f'prometheus {q}: {r["error"]}')
            continue
        for s in r['data']['result']:
            if len(s['values']) < measure / 15 - 2:
                issues.append(f'prometheus {q}: only {len(s["values"])} points')
    tel = sm['resources_mean'].get('ns_cpu_cores', {})
    tcpu = next((v for k, v in tel.items() if 'telemetry' in k), None)
    info['telemetry_cpu_mcores'] = None if tcpu is None else round(tcpu * 1000, 1)
    if cond == 'C0' and tcpu and tcpu * 1000 > 2:
        issues.append(f'C0 but telemetry CPU {tcpu * 1000:.1f} mcore')
    if cond != 'C0' and (tcpu is None or tcpu * 1000 < 20):
        issues.append(f'{cond} but telemetry CPU {tcpu}')
    live = d / 'live' / 'decisions.ndjson'
    if cond == 'C3':
        acts = {}
        if live.exists():
            for line in open(live):
                x = json.loads(line)
                acts[x['action']] = acts.get(x['action'], 0) + 1
        info['responder_actions'] = acts
        if set(acts) - {'observe'}:
            issues.append(f'C3 watch run took actions {acts}')
        if (st.get('responder') or {}).get('error'):
            issues.append('responder error')
    elif live.exists():
        issues.append('responder ran outside C3')
    if st.get('cleanup_errors'):
        issues.append(f'cleanup errors {st["cleanup_errors"]}')
    return {'run': d.name, 'kind': 'perf', 'condition': cond, 'users': st.get('users', 10), 'label': st['label'],
            'recomputed': mine, 'info': info, 'issues': issues}


def audit_blast(d):
    st = load(d / 'status.json')
    state, issues = st['state'] if 'state' in st else d.name.split('-')[2], []
    want = 'C2' if state == 'B1' else 'C1'
    o = load(d / 'before.json')
    if shape(o) != EXPECTED[want]:
        issues.append(f'before.json is {shape(o)}, expected {want}')
    targets = load(d / 'targets.json')
    if len(targets) != 22:
        issues.append(f'{len(targets)} targets, expected 22')
    def recount(p):
        reached = set()
        for line in open(p):
            x = json.loads(line)
            if x.get('result') == 'connected' and str(x.get('port')) != '65000':
                reached.add(x.get('service') or x.get('target'))
        return len(reached)
    n = recount(d / 'sweep.ndjson')
    if n != st['sweep']['services_reached']:
        issues.append(f'sweep recount {n} vs status {st["sweep"]["services_reached"]}')
    if st.get('cleanup_errors'):
        issues.append(f'cleanup errors {st["cleanup_errors"]}')
    return {'run': d.name, 'kind': 'blast', 'state': state, 'reached_recount': n, 'issues': issues}


def audit_d(d):
    st, issues, cases = load(d / 'status.json'), [], []
    for a in sorted(glob.glob(str(d / 'd*-auto' / 'acceptance.json'))):
        c = load(a)
        cases.append(c['id'])
        if not c.get('passed'):
            issues.append(f'{c["id"]} not passed')
        if c['normal_charge_ok'] != 30 or c['shopping_confirmed'] != 18:
            issues.append(f'{c["id"]} legit traffic affected')
    if len(cases) != 10:
        issues.append(f'{len(cases)} cases, expected 10')
    if st.get('status') != 'completed' or st.get('cleanup_errors'):
        issues.append('run not completed cleanly')
    return {'run': d.name, 'kind': 'latency-D', 'cases': len(cases), 'issues': issues}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--runs-root', type=Path, required=True)
    ap.add_argument('--d-run', default='gd6-s2-20261210T115524Z-1692842')
    ap.add_argument('--out', type=Path, required=True)
    a = ap.parse_args()
    res = []
    for d in sorted(a.runs_root.glob('gd7-perf-*')):
        st = load(d / 'status.json')
        if st.get('status') == 'completed' and not st.get('pilot'):
            res.append(audit_perf(d))
    for d in sorted(a.runs_root.glob('gd7-blast-B*-rep*')):
        res.append(audit_blast(d))
    res.append(audit_d(a.runs_root / a.d_run))
    # no two measured runs may overlap in time (lab lock)
    spans = []
    for d in sorted(a.runs_root.glob('gd7-perf-*')) + sorted(a.runs_root.glob('gd7-blast-*')):
        st = load(d / 'status.json')
        if st.get('started_ns') and st.get('finished_ns'):
            spans.append((st['started_ns'], st['finished_ns'], d.name))
    spans.sort()
    overlaps = [(x[2], y[2]) for x, y in zip(spans, spans[1:]) if y[0] < x[1]]
    out = {'runs': res, 'overlapping_runs': overlaps,
           'summary': {'audited': len(res), 'with_issues': [r['run'] for r in res if r['issues']]}}
    a.out.write_text(json.dumps(out, indent=2) + '\n')
    print(json.dumps(out['summary'], indent=1), 'overlaps:', overlaps)
    for r in res:
        if r['issues']:
            print(r['run'], r['issues'])


if __name__ == '__main__':
    main()
