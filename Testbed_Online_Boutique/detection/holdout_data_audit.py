"""Independent read-only audit: original raw/normalized -> canonical -> ALL windows.

Does not import prepare.py or reuse its Aggregate/window_rows implementation.
Uses binary search and prefix sums, including one prefix per distinct value.
"""
import argparse
import bisect
from collections import Counter, defaultdict
from datetime import datetime, timezone
import gzip
import hashlib
import itertools
import ipaddress
import json
from pathlib import Path
import time
import tarfile

import numpy as np
import pyarrow.parquet as pq

LAB = Path(__file__).resolve().parent.parent
NS = 10**9
CONFIGS = {'T10': (10, 10), 'R5': (5, 1), 'R10': (10, 1), 'R30': (30, 1)}


def need(ok, why):
    if not ok:
        raise ValueError(why)


def read(p):
    return json.loads(p.read_text(encoding='utf-8-sig'))


def sha(p):
    h = hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda: f.read(1024**2), b''):
            h.update(b)
    return h.hexdigest()


def timestamp(s):
    date, zone = s[:19], s[19:]
    fraction = ''
    if zone.startswith('.'):
        n = 1
        while n < len(zone) and zone[n].isdigit():
            n += 1
        fraction, zone = zone[1:n], zone[n:]
    dt = datetime.fromisoformat(date + zone.replace('Z', '+00:00')).astimezone(timezone.utc)
    delta = dt - datetime(1970, 1, 1, tzinfo=timezone.utc)
    return (delta.days * 86400 + delta.seconds) * NS + int(fraction.ljust(9, '0') or '0')


def address(s):
    try:
        a = ipaddress.ip_address(s)
        return str(a.ipv4_mapped) if isinstance(a, ipaddress.IPv6Address) and a.ipv4_mapped else str(a)
    except (ValueError, TypeError):
        return None


def interval_sum(values, lo, hi):
    pref = np.r_[np.int64(0), np.cumsum(values, dtype=np.int64)]
    return pref[hi] - pref[lo]


def distinct(values, lo, hi):
    out = np.zeros(len(lo), dtype=np.int64)
    for v in set(values) - {None}:
        out += interval_sum(np.array([x == v for x in values]), lo, hi) > 0
    return out


def all_features(events, starts, ends, w):
    times = np.array([e['timestamp_ns'] for e, g in events], dtype=np.int64)
    lo, hi = np.searchsorted(times, starts, side='left'), np.searchsorted(times, ends, side='left')
    kinds = [e['event_type'] for e, g in events]
    sums = lambda mask: interval_sum(np.asarray(mask), lo, hi)
    count = lambda k: sums([v == k for v in kinds])
    tcp = [k in ('tcp_send', 'tcp_connect_attempt') for k in kinds]
    sockets = [(e['socket'] or {}) for e, g in events]
    sends = [e['bytes_requested'] if k == 'tcp_send' else 0 for (e, g), k in zip(events, kinds)]
    missing = sums([v is None for v in sends])
    byte_sum = sums([v or 0 for v in sends]).astype(object)
    byte_sum[missing > 0] = None
    file_missing = sums([k == 'file_read_permission' and e['kernel_return'] is None for (e, g), k in zip(events, kinds)])
    allowed = sums([k == 'file_read_permission' and e['kernel_return'] == 0 for (e, g), k in zip(events, kinds)]).astype(object)
    denied = sums([k == 'file_read_permission' and e['kernel_return'] is not None and e['kernel_return'] < 0 for (e, g), k in zip(events, kinds)]).astype(object)
    allowed[file_missing > 0] = None
    denied[file_missing > 0] = None
    f = {'event_count': hi - lo, 'tcp_attempt_count': count('tcp_connect_attempt'), 'tcp_attempt_rate': count('tcp_connect_attempt') / w,
         'tcp_send_count': count('tcp_send'), 'tcp_send_rate': count('tcp_send') / w,
         'bytes_requested_sum': byte_sum, 'bytes_requested_rate': np.array([None if b is None else b / w for b in byte_sum], dtype=object),
         'distinct_destination_ips': distinct([s.get('dst_ip') if t else None for s, t in zip(sockets, tcp)], lo, hi),
         'distinct_destination_ports': distinct([s.get('dst_port') if t else None for s, t in zip(sockets, tcp)], lo, hi),
         'distinct_destination_services': distinct([e['destination_service'] if t else None for (e, g), t in zip(events, tcp)], lo, hi),
         'process_exec_count': count('process_exec'), 'process_exit_count': count('process_exit'), 'exec_rate': count('process_exec') / w,
         'distinct_exec_binaries': distinct([e['binary'] if k == 'process_exec' else None for (e, g), k in zip(events, kinds)], lo, hi),
         'shell_exec_count': sums([k == 'process_exec' and Path(e['binary'] or '').name in {'sh','bash','dash','ash','zsh','ksh'} for (e, g), k in zip(events, kinds)]),
         'network_tool_exec_count': sums([k == 'process_exec' and Path(e['binary'] or '').name in {'curl','wget','nmap','nc','netcat','socat','telnet'} for (e, g), k in zip(events, kinds)]),
         'sensitive_file_permission_count': count('file_read_permission'), 'file_return_allowed_count': allowed, 'file_return_denied_count': denied,
         'tcp_socket_missing_count': sums([t and (not s.get('dst_ip') or s.get('dst_port') is None) for t, s in zip(tcp, sockets)]),
         'tcp_send_bytes_missing_count': missing}
    for cls in ('service','node','other','unresolved'):
        f[('service_destination_count' if cls == 'service' else cls + '_destination_count')] = sums([t and e['destination_class'] == cls for (e, g), t in zip(events, tcp)])
    labels = {label: sums([g['label'] == label for e, g in events]) for label in ('normal','attack','unknown')}
    return f, labels


def same(actual, expected, why):
    need(len(actual) == len(expected), why + ': length')
    missing_a = np.array([a is None for a in actual], dtype=bool)
    missing_b = np.array([b is None for b in expected], dtype=bool)
    need(np.array_equal(missing_a, missing_b), why + ': missing mask')
    aa = np.array([0 if a is None else a for a in actual], dtype=np.float64)
    bb = np.array([0 if b is None else b for b in expected], dtype=np.float64)
    need(np.isfinite(aa).all() and np.isfinite(bb).all(), why + ': nonfinite')
    need(np.allclose(aa, bb, rtol=1e-13, atol=1e-13), why)


def audit(data, output):
    started = time.perf_counter()
    def freeze_check():
        frozen=read(LAB/'detection/holdout-20261203/frozen.json')
        plan=read(LAB/'experiments/repeat-protocol-v3.json')
        need(sha(LAB/'detection/holdout-20261203/frozen.json')==plan['detector_freeze']['sha256'],'Preregistered freeze manifest changed')
        need(sha(LAB/'experiments/repeat-protocol-v3.json')==read(LAB/'detection/holdout-20261203/launch.json')['protocol_sha256'],'Protocol differs from launch')
        need(frozen['fit_allowed'] is False and frozen['retuning_allowed'] is False,'Evaluation contract changed')
        for name,digest in frozen['files_sha256'].items():need(sha(LAB/name)==digest,'Baseline changed: '+name)
    freeze_check()
    batch_name=read(data/'pipeline-provenance.json')['batch']
    batch_path=LAB/'runs'/batch_name
    batch = read(batch_path/'batch.json')
    need(batch['status']=='completed' and not batch.get('final_environment_errors') and not batch.get('final_environment_error'),'Acquisition/final health failed')
    need(read(batch_path/'cohort-review.json')['passed'],'Evidence review failed')
    need(sha(batch_path/'protocol.json')==sha(LAB/'experiments/repeat-protocol-v3.json')==batch['protocol_sha256'],'Acquisition protocol changed')
    need(all(c['status']=='completed' and not c.get('carried_forward') for c in batch['cases']),'Old/incomplete cases in new cohort')
    registry = read(data / 'run-registry.json')
    need(len(registry) == 24 and len({c['run_id'] for c in registry}) == 24, 'Registry cardinality')
    source = {c['run_id']: c for c in batch['cases']}
    need(set(source) == {c['run_id'] for c in registry}, 'Registry differs from locked batch')
    need(Counter(c['split'] for c in registry) == {'holdout':24}, 'All new runs must be evaluation-only')
    for c in registry:
        need(c['split'] == 'holdout' and not c.get('carried_forward'), 'Old/development run in holdout')
        need(all(c[k] == source[c['run_id']][k] for k in ('case_id','round','family','variant','actor_node')), 'Registry case identity')
        need(sha(LAB/'runs'/c['run_id']/'dataset.tar.gz') == source[c['run_id']]['archive'], 'Archive differs from locked batch')
    for family in ('S4','S5'):
        for rnd in (1,2,3):
            pair = [c for c in registry if c['family'] == family and c['round'] == rnd]
            need(len(pair) == 2 and len({c['split'] for c in pair}) == 1 and {c['variant'] for c in pair} == {'action','control'}, 'Broken matched pair')
    for name, digest in read(data / 'input-checksums.json').items():
        need(sha(LAB / name) == digest, 'Original input changed: ' + name)
    for line in (data / 'SHA256SUMS').read_text().splitlines():
        digest, name = line.split('  ',1)
        need(sha(data / name) == digest, 'Artifact changed: ' + name)
    allow = read(data / 'feature-allowlist.json')
    forbidden = {'label','scenario_id','phase','operation_id','evidence','schema_version','is_actor'}
    need(not (set(allow['primary']) & forbidden), 'Answer in feature allowlist')
    total, window_count = Counter(), Counter()
    baseline_values = {cfg: defaultdict(list) for cfg in CONFIGS}
    baseline_rows = Counter()
    details = []
    for c in registry:
        run, rid = LAB / 'runs' / c['run_id'], c['run_id']
        manifest = read(run / 'manifest.json')
        timeline = [json.loads(s) for s in (run / 'timeline.ndjson').read_text().splitlines()]
        start = next(timestamp(p['time']) for p in timeline if p['phase'] == ('measurement' if c['family'] == 'S0' else 'pre_attack'))
        end = timestamp(manifest['measurement_end'])
        groups, native_index = defaultdict(list), {}
        count = 0
        with gzip.open(data / f'canonical/{rid}.ndjson.gz','rt',encoding='utf-8') as cf, gzip.open(data / f'ground-truth/events/{rid}.ndjson.gz','rt',encoding='utf-8') as gf:
            for cl, gl in itertools.zip_longest(cf,gf):
                need(cl is not None and gl is not None, 'Unequal canonical/GT lengths')
                e, g = json.loads(cl), json.loads(gl)
                count += 1
                need(e['normalized_line'] == g['normalized_line'] == count and e['run_id'] == rid, 'Canonical identity')
                key = (e['raw_file'],e['raw_line'])
                need(key == (g['raw_file'],g['raw_line']) and key not in native_index, 'Raw reference duplicate/alignment')
                need(e['timestamp_ns'] == timestamp(e['timestamp_original']) == timestamp(e['timestamp_utc']), 'Nanosecond timestamp')
                native_index[key] = (e['timestamp_original'],e['event_type'],e['pod_uid'],e['binary'],e['bytes_requested'],g['label'],g['phase'],False,e['socket'],e['file_path'],e['kernel_return'])
                total[g['label']] += 1
                if start <= e['timestamp_ns'] < end:
                    groups[e['pod_uid']].append((e,g))
        # Re-read original immutable archive, not the published preview or builder report.
        normalized_count = raw_count = 0
        with tarfile.open(run / 'dataset.tar.gz','r|gz') as tf:
            for m in tf:
                if m.name.startswith('raw/') and m.name.endswith('.ndjson'):
                    for number,line in enumerate(tf.extractfile(m),1):
                        key = (m.name,number)
                        if key not in native_index:
                            continue
                        raw = json.loads(line)
                        payload = next((raw[k] for k in ['process_exec','process_exit','process_kprobe'] if k in raw), {})
                        proc = payload.get('process') or {}
                        v = native_index[key]
                        need((raw['time'],proc.get('pod',{}).get('uid'),proc.get('binary')) == (v[0],v[2],v[3]), 'Raw native identity')
                        requested = next((a['int_arg'] for a in payload.get('args',[]) if 'int_arg' in a), None) if v[1] == 'tcp_send' else None
                        need(requested == v[4], 'Raw send byte enrichment')
                        sock = next((a['sock_arg'] for a in payload.get('args',[]) if 'sock_arg' in a),None)
                        expected_sock = {'src_ip':address(sock.get('saddr')),'src_port':sock.get('sport'),'dst_ip':address(sock.get('daddr')),'dst_port':sock.get('dport')} if sock else None
                        need(v[8] == expected_sock, 'Raw socket normalization')
                        file_path = next((a['file_arg'].get('path') for a in payload.get('args',[]) if 'file_arg' in a),None)
                        ret=payload.get('return')
                        if isinstance(ret,dict):ret=ret.get('int_arg',ret.get('long_arg'))
                        if not isinstance(ret,int):ret=None
                        need(v[9] == file_path and v[10] == ret, 'Raw file/return normalization')
                        native_index[key] = (*v[:7], True,*v[8:])
                        raw_count += 1
                elif m.name == 'normalized.ndjson':
                    for line in tf.extractfile(m):
                        r = json.loads(line)
                        v = native_index[(r['raw_file'],r['raw_line'])]
                        need((r['timestamp'],r['event_type'],r['pod_uid'],r['binary'],r['label'],r['phase']) == (v[0],v[1],v[2],v[3],v[5],v[6]), 'Original normalized/label changed')
                        normalized_count += 1
        need(raw_count == normalized_count == count and all(v[7] for v in native_index.values()), 'Source count mismatch')
        del native_index
        supports, expected_supports = {}, {}
        for cfg,(w,step) in CONFIGS.items():
            stem = f'{cfg}/{c["split"]}/{rid}.parquet'
            t = pq.read_table(data / 'windows' / stem)
            gt = pq.read_table(data / 'ground-truth/windows' / stem).to_pylist()
            need(set(t.column_names) == set(allow['primary'] + allow['metadata']), 'Extra feature column')
            rows = t.to_pylist()
            need(len(rows) == len(gt), 'Window/GT count')
            bypod = defaultdict(list)
            for r,g in zip(rows,gt):
                need(r['run_id'] == rid and r['sample_id'] == g['sample_id'], 'Sample identity')
                need(r['sample_id'] == hashlib.sha256(f'{rid}|{r["pod_uid"]}|{cfg}|{r["end_ns"]}'.encode()).hexdigest()[:32], 'Wrong sample hash')
                need(r['end_ns'] - r['start_ns'] == w*NS and r['start_ns'] >= start and r['end_ns'] <= end and r['end_ns'] % (step*NS) == 0, 'Boundary/grid violation')
                bypod[r['pod_uid']].append((r,g))
            cfg_support = set()
            eligible_common = set()
            first = ((start + w*NS + step*NS-1)//(step*NS))*step*NS
            for pod,events in groups.items():
                events.sort(key=lambda eg:eg[0]['timestamp_ns'])
                times = np.array([e['timestamp_ns'] for e,g in events],dtype=np.int64)
                grid = np.arange(first,end+1,step*NS,dtype=np.int64)
                occupied = np.searchsorted(times,grid) > np.searchsorted(times,grid-w*NS)
                expected_ends = grid[occupied]
                common_first = ((start+30*NS+10*NS-1)//(10*NS))*10*NS
                eligible_common.update((pod,int(t)) for t in expected_ends if t >= common_first and t % (10*NS) == 0)
                pairs = sorted(bypod.pop(pod,[]),key=lambda rg:rg[0]['end_ns'])
                need([r['end_ns'] for r,g in pairs] == expected_ends.tolist(), 'Omitted/extra/duplicated windows')
                starts = expected_ends - w*NS
                computed, labels = all_features(events,starts,expected_ends,w)
                need(set(computed) == set(allow['primary']), 'Independent feature contract')
                for name,values in computed.items():
                    same([r[name] for r,g in pairs],values,f'{rid}/{cfg}/{pod}/{name}')
                for label,values in labels.items():
                    same([g[label+'_events'] for r,g in pairs],values,'Window label counts')
                for i,(r,g) in enumerate(pairs):
                    label = 'attack' if labels['attack'][i] else 'unknown' if labels['unknown'][i] else 'normal'
                    need(g['label'] == label, 'Wrong window label')
                    if g['common_support']:
                        cfg_support.add((pod,r['end_ns']))
                    if c['split'] == 'train' and label == 'normal':
                        baseline_rows[cfg] += 1
                        for name in computed:
                            if r[name] is not None:
                                baseline_values[cfg][name].append(r[name])
            need(not bypod, 'Unknown window Pod')
            supports[cfg] = cfg_support
            expected_supports[cfg] = eligible_common
            window_count[cfg] += len(rows)
        need(all(v == supports['T10'] for v in supports.values()), 'Different common support')
        expected_common = set.intersection(*expected_supports.values())
        need(all(v == expected_common for v in supports.values()), 'Incorrect/incomplete common support')
        details.append({'run_id':rid,'source_events_rechecked':count,'all_25_features_recomputed':True})
        print(f'{len(details)}/24 source and all features verified: {rid}',flush=True)
    need(total == read(data/'dataset-manifest.json')['labels'], 'Prepared totals differ from independently re-read source labels')
    need(not any(baseline_rows.values()) and not (data/'baseline').exists(),'Holdout must not fit training statistics')
    freeze_check()
    report = {'passed':True,'status':'complete','auditor_sha256':sha(Path(__file__)),'audit_method':'Independent raw/normalized replay + numpy binary search/prefix sums; no imports from builder',
              'original_labels':total,'windows_checked':window_count,'feature_values_recomputed':sum(window_count.values())*25,
              'baseline_fit_performed':False,'all_rows_evaluation_only':True,'inputs_and_artifact_checksums_verified':True,'runs':details,
              'data_checksum_manifest_sha256':sha(data/'SHA256SUMS'),
              'implementation_origin':'Adapted strict_audit.py: registry/expected totals generalized for new evaluation-only cohort; raw/feature recomputation unchanged',
              'elapsed_seconds':round(time.perf_counter()-started,2),'scope':'Data integrity and feature implementation, not detector performance or independent re-annotation of attack intent'}
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k!='runs'}),flush=True)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--dataset',type=Path,default=LAB/'derived/gd5-holdout-20261203')
    ap.add_argument('--report',type=Path,default=LAB/'detection/holdout-20261203/data-audit.json')
    a = ap.parse_args()
    from semantic_release_gate import write_report
    write_report(a.report.resolve(),{'passed':False,'status':'running'})
    try:audit(a.dataset.resolve(),a.report.resolve())
    except BaseException as error:
        write_report(a.report.resolve(),{'passed':False,'status':'failed','error':str(error)})
        raise
