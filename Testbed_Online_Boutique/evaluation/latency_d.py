"""GD7 block D: per-case detection/mitigation timeline from one run_s2.py run (read-only).

  python3 evaluation/latency_d.py runs/gd6-s2-... --out evaluation/results-latency-d.json

t_attack   first source Charge RPC started   (actor clock, worker node)
t_event    kernel timestamp of the first event that produced the quarantine decision
t_decision live_s2 decision                  (CP clock)
t_ack      API server returned the NetworkPolicy (CP clock)
t_block    completion of the first failed source RPC after t_ack (actor clock).
           Upper bound: includes the 3 s RPC deadline and 2 s pacing.
Cross-node differences carry the clock offset between nodes (bounded separately).
"""
import argparse, json
from pathlib import Path


def rows(path):
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()] if path.exists() else []


def case_timeline(d):
    acc = json.loads((d / 'acceptance.json').read_text())
    decisions = rows(d / 'decisions.ndjson')
    act = [r for r in decisions if r.get('action') == 'quarantined']
    src = sorted(rows(d / 'source.ndjson'), key=lambda r: r['started_ns'])
    if len(act) != 1 or not src:
        return {'case': d.name, 'usable': False, 'reason': 'expected one quarantine decision and source receipts'}
    a = act[0]
    lease = a['lease']
    t_attack = src[0]['started_ns']
    failed_after = [r for r in src if r['code'] != 'OK' and r['time_ns'] >= lease['ack_ns']]
    t_block = failed_after[0]['time_ns'] if failed_after else None
    ms = lambda x, y: None if x is None or y is None else (y - x) / 1e6
    return {'case': d.name, 'node': acc.get('node'), 'usable': True,
            'attack_to_event_ms': ms(t_attack, a['event_ns']),
            'event_to_decision_ms': ms(a['event_ns'], a['decision_ns']),
            'received_to_decision_ms': ms(a['received_ns'], a['decision_ns']),
            'decision_to_ack_ms': ms(a['decision_ns'], lease['ack_ns']),
            'ack_to_first_failed_rpc_ms': ms(lease['ack_ns'], t_block),
            'attack_to_first_failed_rpc_ms': ms(t_attack, t_block),
            'source_rpc_ok': acc['source_ok'], 'source_rpc_failed': acc['source_failed'],
            'legit_charge_ok': acc['normal_charge_ok'], 'shopping_confirmed': acc['shopping_confirmed']}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('run', type=Path)
    ap.add_argument('--out', type=Path, required=True)
    a = ap.parse_args()
    status = json.loads((a.run / 'status.json').read_text())
    cases = [case_timeline(a.run / c['id']) for c in status.get('cases', []) if c.get('mode') == 'auto']
    usable = [c for c in cases if c['usable']]
    keys = [k for k in (usable[0] if usable else {}) if k.endswith('_ms')]
    summary = {}
    for k in keys:
        v = sorted(c[k] for c in usable if c[k] is not None)
        if v:
            summary[k] = {'median': v[len(v) // 2] if len(v) % 2 else (v[len(v) // 2 - 1] + v[len(v) // 2]) / 2,
                          'min': v[0], 'max': v[-1], 'n': len(v)}
    total_ok = sum(c['source_rpc_ok'] for c in usable)
    total = total_ok + sum(c['source_rpc_failed'] for c in usable)
    result = {'run': status['run_id'], 'run_status': status['status'], 'cases': cases, 'summary_ms': summary,
              'blocked_attack_ratio': None if not total else (total - total_ok) / total,
              'attack_rpcs': total, 'attack_rpcs_ok': total_ok, 'note': __doc__.strip().splitlines()[0]}
    a.out.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({'cases': len(cases), 'usable': len(usable), 'blocked_ratio': result['blocked_attack_ratio']}))


if __name__ == '__main__':
    main()
