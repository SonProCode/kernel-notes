"""Offline, evidence-preserving GD5 preparation. Does not contact the cluster."""
from __future__ import annotations

import argparse
import bisect
from collections import Counter, defaultdict, deque
from contextlib import contextmanager
import csv
from datetime import datetime, timezone, timedelta
import gzip
import hashlib
import ipaddress
import json
import math
from pathlib import Path, PurePosixPath
import random
import re
import shutil
import sqlite3
import sys
import tarfile
import time

import psutil
import pyarrow as pa
import pyarrow.parquet as pq
import yaml

HERE = Path(__file__).resolve().parent
LAB = HERE.parent
NS = 1_000_000_000
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
KINDS = ('tcp_connect_attempt', 'tcp_send', 'process_exec', 'process_exit', 'file_read_permission')
SHELLS = {'sh', 'bash', 'dash', 'ash', 'zsh', 'ksh'}
NET_TOOLS = {'curl', 'wget', 'nmap', 'nc', 'netcat', 'socat', 'telnet'}
FEATURES = {
    'event_count': 'Số sự kiện quan sát được thuộc năm loại hỗ trợ',
    'tcp_attempt_count': 'Số lần thử TCP tại hook entry; không phải số kết nối thành công',
    'tcp_attempt_rate': 'tcp_attempt_count / W, lần thử/giây',
    'tcp_send_count': 'Số sự kiện tcp_sendmsg, không phải số packet/request',
    'tcp_send_rate': 'tcp_send_count / W, sự kiện/giây',
    'bytes_requested_sum': 'Tổng đối số yêu cầu gửi; null nếu có send thiếu đối số',
    'bytes_requested_rate': 'bytes_requested_sum / W, byte yêu cầu/giây',
    'distinct_destination_ips': 'Số IP đích chuẩn hóa trên sự kiện TCP có socket',
    'distinct_destination_ports': 'Số cổng đích trên sự kiện TCP có socket',
    'distinct_destination_services': 'Số Service đích ánh xạ được bằng IP + cổng',
    'service_destination_count': 'Số sự kiện TCP có đích Service đã ánh xạ',
    'node_destination_count': 'Số sự kiện TCP tới IP node và không khớp cổng Service',
    'other_destination_count': 'Số sự kiện TCP có IP hợp lệ ngoài đích Service/node; không gọi là Internet',
    'unresolved_destination_count': 'Số sự kiện TCP thiếu/không chuẩn hóa được đích hoặc ánh xạ mơ hồ',
    'process_exec_count': 'Số sự kiện exec quan sát trong W, không phải số process sống',
    'process_exit_count': 'Số sự kiện exit quan sát trong W',
    'exec_rate': 'process_exec_count / W, sự kiện/giây',
    'distinct_exec_binaries': 'Số binary khác nhau trên các sự kiện process_exec',
    'shell_exec_count': 'Exec có basename trong danh mục shell tĩnh; không tự đồng nghĩa attack',
    'network_tool_exec_count': 'Exec có basename trong danh mục công cụ mạng tĩnh',
    'sensitive_file_permission_count': 'Số hook file permission trong policy đường dẫn đã cấu hình',
    'file_return_allowed_count': 'Số file hook có return == 0; null nếu có file hook thiếu return',
    'file_return_denied_count': 'Số file hook có return < 0; null nếu có file hook thiếu return',
    'tcp_socket_missing_count': 'Số sự kiện TCP thiếu IP hoặc cổng đích',
    'tcp_send_bytes_missing_count': 'Số tcp_send không có bytes_requested hợp lệ',
}
EXPLORATORY = {
    'declared_edge_deviation_count': 'Cạnh Service không nằm trong ma trận, chỉ tính khi biết source role từ snapshot',
    'declared_edge_eligible_count': 'Sự kiện có cả source role độc lập và destination Service để đối chiếu',
}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def js(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + '\n', encoding='utf-8')


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def ns_time(value):
    """Parse RFC3339 without rounding nanoseconds through float or microseconds."""
    m = re.fullmatch(r'(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d{1,9}))?(Z|[+-]\d\d:\d\d)', value or '')
    check(m is not None, f'Invalid RFC3339 timestamp: {value!r}')
    dt = datetime.fromisoformat(m[1] + m[3].replace('Z', '+00:00')).astimezone(timezone.utc)
    delta = dt - EPOCH
    return (delta.days * 86400 + delta.seconds) * NS + int((m[2] or '').ljust(9, '0'))


def utc(value):
    seconds, nano = divmod(value, NS)
    return (EPOCH + timedelta(seconds=seconds)).strftime('%Y-%m-%dT%H:%M:%S') + f'.{nano:09d}Z'


def ip(value):
    try:
        a = ipaddress.ip_address(value)
        return str(a.ipv4_mapped) if isinstance(a, ipaddress.IPv6Address) and a.ipv4_mapped else str(a)
    except (ValueError, TypeError):
        return None


@contextmanager
def gz_lines(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('wb') as raw:
        with gzip.GzipFile(fileobj=raw, filename='', mode='wb', mtime=0, compresslevel=3) as f:
            yield f


def source_hash():
    return {p.name: sha(p) for p in sorted(HERE.iterdir()) if p.is_file() and p.suffix in ('.py', '.yaml', '.txt')}


class Memory:
    def __init__(self, limit):
        self.limit = limit * 1024 * 1024
        self.peak = 0
        self.process = psutil.Process()

    def sample(self):
        info = self.process.memory_info()
        self.peak = max(self.peak, info.rss, getattr(info, 'peak_wset', 0))
        check(self.peak < self.limit, 'RSS budget exceeded; no further runs processed')


def raw_info(raw):
    for key in ('process_exec', 'process_exit', 'process_kprobe'):
        payload = raw.get(key)
        if not isinstance(payload, dict):
            continue
        proc = payload.get('process') or {}
        pod = proc.get('pod') or {}
        if pod.get('namespace') != 'boutique':
            return None
        if key == 'process_kprobe':
            if payload.get('policy_name') == 'boutique-file-read':
                kind = 'file_read_permission'
            elif payload.get('policy_name') == 'boutique-tcp-connect':
                kind = {'tcp_connect': 'tcp_connect_attempt', 'tcp_sendmsg': 'tcp_send'}.get(payload.get('function_name'))
            else:
                return None
            if not kind:
                return None
        else:
            kind = key
        args = payload.get('args') or []
        sock = next((a['sock_arg'] for a in args if isinstance(a.get('sock_arg'), dict)), None)
        requested = next((a['int_arg'] for a in args if 'int_arg' in a), None) if kind == 'tcp_send' else None
        file_path = next((a['file_arg'].get('path') for a in args if isinstance(a.get('file_arg'), dict)), None)
        ret = payload.get('return')
        if isinstance(ret, dict):
            ret = ret.get('int_arg', ret.get('long_arg'))
        if not isinstance(ret, int):
            ret = None
        container = pod.get('container') or {}
        return {
            'timestamp': raw.get('time'), 'kind': kind, 'pod_uid': pod.get('uid'),
            'binary': proc.get('binary'), 'pid': proc.get('pid'), 'exec_id': proc.get('exec_id'),
            'parent_exec_id': (payload.get('parent') or {}).get('exec_id') or proc.get('parent_exec_id'),
            'cwd': proc.get('cwd'), 'arguments': proc.get('arguments'),
            'container': container.get('name'), 'container_id': container.get('id'),
            'container_pid': container.get('pid'), 'policy': payload.get('policy_name'),
            'function': payload.get('function_name'), 'socket': sock,
            'bytes_requested': requested if isinstance(requested, int) and requested >= 0 else None,
            'file_path': file_path, 'kernel_return': ret,
            'pod': pod.get('name'), 'workload': pod.get('workload'),
            'namespace': pod.get('namespace'), 'node': raw.get('node_name'),
        }
    return None


class Topology:
    def __init__(self, run):
        before = read_json(run / 'boutique-before.json')['items']
        after = read_json(run / 'boutique-after.json')['items']
        self.mapping = self.addresses(before)
        self.mapping_stable = self.mapping == self.addresses(after)
        check(self.mapping_stable, f'Service/EndpointSlice mapping changed: {run.name}')
        self.node_ips = set()
        for n in read_json(run / 'nodes-before.json')['items']:
            self.node_ips.update(ip(a['address']) for a in n.get('status', {}).get('addresses', []) if a['type'] in ('InternalIP', 'ExternalIP'))
        self.node_ips.discard(None)
        roles = {row['source'] for row in csv.DictReader((LAB / 'experiments/expected-communications.csv').open(encoding='utf-8'))}
        roles.update(row['destination'] for row in csv.DictReader((LAB / 'experiments/expected-communications.csv').open(encoding='utf-8')))
        self.source_roles = {}
        for p in before:
            if p['kind'] != 'Pod':
                continue
            app = p['metadata'].get('labels', {}).get('app')
            if app in roles:
                self.source_roles[p['metadata']['uid']] = app
        with (LAB / 'experiments/expected-communications.csv').open(encoding='utf-8') as f:
            self.allowed = {(r['source'], r['destination']) for r in csv.DictReader(f) if r['deployed'] == 'True'}

    @staticmethod
    def addresses(items):
        result = defaultdict(set)
        for item in items:
            if item['kind'] == 'Service':
                for address in item['spec'].get('clusterIPs', [item['spec'].get('clusterIP')]):
                    address = ip(address)
                    if address:
                        for p in item['spec']['ports']:
                            if p.get('protocol', 'TCP') == 'TCP':
                                result[address, p['port']].add(item['metadata']['name'])
            if item['kind'] == 'EndpointSlice':
                name = item['metadata'].get('labels', {}).get('kubernetes.io/service-name')
                for ep in item.get('endpoints', []):
                    for address in ep.get('addresses', []):
                        for p in item.get('ports', []):
                            if name and p.get('port') and p.get('protocol', 'TCP') == 'TCP':
                                result[ip(address), p['port']].add(name)
        return {k: tuple(sorted(v)) for k, v in result.items()}

    def destination(self, address, port):
        if not address or not isinstance(port, int):
            return None, 'unresolved'
        names = self.mapping.get((address, port), ())
        if len(names) == 1:
            return names[0], 'service'
        if names:
            return None, 'unresolved'
        return None, 'node' if address in self.node_ips else 'other'


def phase_bounds(run, manifest):
    phases = [json.loads(s) for s in (run / 'timeline.ndjson').read_text(encoding='utf-8').splitlines() if s.strip()]
    marks = [(ns_time(p['time']), p['phase']) for p in phases]
    check(marks == sorted(marks), 'Unordered timeline')
    start_phase = 'measurement' if manifest['scenario_id'] == 'S0' and 's4' not in manifest and 's5' not in manifest else 'pre_attack'
    start = next(t for t, p in marks if p == start_phase)
    end = ns_time(manifest['measurement_end'])
    check(end > start, 'Invalid evaluation range')
    return marks, start, end


def capture_metrics(run):
    counters = []
    for name in ('metrics-before.json', 'metrics-after.json'):
        d = read_json(run / name)
        loss = d['loss_and_export']
        check(loss['status'] == 'success', 'Loss metrics query failed')
        values = {(r['metric']['node'], r['metric']['__name__']): float(r['value'][1]) for r in loss['data']['result']}
        counters.append(values)
        up = d['agent_up']
        check(up['status'] == 'success' and {r['metric'].get('node') for r in up['data']['result'] if r['value'][1] == '1'} == {'lab-w1', 'lab-w2'}, 'Agent up metrics missing')
    check(len(counters[0]) == 8 and set(counters[0]) == set(counters[1]), 'Incomplete loss counter coverage')
    deltas = {f'{node}/{metric}': counters[1][node, metric] - value for (node, metric), value in counters[0].items()}
    check(all(v == 0 for v in deltas.values()), 'Loss/export counters increased or reset')
    return deltas


def verify_example(events, example):
    """Independent naive replay for sampled windows, separate from deque implementation."""
    check(bool(events), 'Empty QA window')
    lo, hi = ns_time(example['start_utc']), ns_time(example['end_utc'])
    check(all(lo <= e['ts'] < hi for e in events), 'Noncausal QA input')
    f = example['features']
    kinds = Counter(e['kind'] for e in events)
    labels = Counter(e['label'] for e in events)
    check(f['event_count'] == len(events), 'QA event count mismatch')
    check(all(example['label_counts'][label] == labels[label] for label in ('normal', 'attack', 'unknown')), 'QA label count mismatch')
    for kind, col in [('tcp_connect_attempt', 'tcp_attempt_count'), ('tcp_send', 'tcp_send_count'), ('process_exec', 'process_exec_count'), ('process_exit', 'process_exit_count'), ('file_read_permission', 'sensitive_file_permission_count')]:
        check(f[col] == kinds[kind], f'QA kind count mismatch {kind}')
    tcp = [e for e in events if e['kind'] in ('tcp_connect_attempt', 'tcp_send')]
    for src, col in [('dst_ip', 'distinct_destination_ips'), ('dst_port', 'distinct_destination_ports'), ('destination_service', 'distinct_destination_services')]:
        check(f[col] == len({e[src] for e in tcp if e[src] is not None}), f'QA distinct mismatch {col}')
    sends = [e['bytes_requested'] for e in events if e['kind'] == 'tcp_send']
    expected = None if any(x is None for x in sends) else sum(sends)
    check(f['bytes_requested_sum'] == expected, 'QA byte sum mismatch')
    check(example['label'] == ('attack' if labels['attack'] else 'unknown' if labels['unknown'] else 'normal'), 'QA label precedence mismatch')
    return True


def registry(protocol, output):
    batch_path = LAB / 'runs' / protocol['batch'] / 'batch.json'
    batch = read_json(batch_path)
    check(batch['status'] == 'completed', 'Batch is not completed')
    check(len(batch['cases']) == protocol['expected_cases'], 'Wrong case count')
    seen, records, inputs = set(), [], {}
    for case in batch['cases']:
        run = LAB / 'runs' / case['run_id']
        check(run.name not in seen, 'Duplicated run')
        seen.add(run.name)
        check(case['status'] == 'completed', f'Incomplete case {case["case_id"]}')
        manifest = read_json(run / 'manifest.json')
        check(manifest['status'] == 'completed' and manifest['dataset_status'] == 'validated', f'Unvalidated {run.name}')
        archive = run / 'dataset.tar.gz'
        digest = sha(archive)
        check(digest == case['archive'], f'Archive hash mismatch {run.name}')
        for p in sorted(run.iterdir()):
            if p.is_file():
                inputs[p.relative_to(LAB).as_posix()] = digest if p == archive else sha(p)
        split = protocol['split_by_round'][case['round']]
        records.append({**{k: case[k] for k in ('case_id', 'round', 'family', 'variant', 'run_id', 'actor_node')},
                        'split': split, 'pair_id': f'{case["family"]}-r{case["round"]}' if case['family'] in ('S4', 'S5') else None,
                        'source_batch': case.get('source_batch', protocol['batch']),
                        'carried_forward': bool(case.get('carried_forward')), 'archive_sha256': digest})
    for family in ('S4', 'S5'):
        for rnd in (1, 2, 3):
            pair = [r for r in records if r['family'] == family and r['round'] == rnd]
            check(len(pair) == 2 and {r['variant'] for r in pair} == {'action', 'control'} and len({r['split'] for r in pair}) == 1, 'Broken matched pair')
    check(Counter(r['split'] for r in records) == Counter(train=8, validation=8, test=8), 'Wrong split sizes')
    check(sum(r['carried_forward'] for r in records) == 5, 'Wrong carried-forward count')
    inputs[batch_path.relative_to(LAB).as_posix()] = sha(batch_path)
    matrix = LAB / 'experiments/expected-communications.csv'
    inputs[matrix.relative_to(LAB).as_posix()] = sha(matrix)
    write_json(output / 'run-registry.json', records)
    write_json(output / 'split-manifest.json', {'unit': 'whole_run_and_matched_pair', 'runs': records,
               'test_is_blind': False, 'caveats': ['Aggregated cohort summaries were seen before splitting', 'Rounds are w1/w2/w1; not node-balanced', 'Five carried-forward cases and 19 new cases']})
    excluded = sorted(p.name for p in (LAB / 'runs').iterdir() if p.is_dir() and (p / 'dataset.tar.gz').exists() and p.name not in seen)
    write_json(output / 'quarantine/excluded-runs.json', {'not_in_main_cohort': excluded, 'reason': 'Not one of the 24 locked registry entries; includes pilots/history/failed/admin-known'})
    write_json(output / 'input-checksums.json', inputs)
    return records, inputs


class Aggregate:
    def __init__(self):
        self.q = deque()
        self.counts = Counter()
        self.sets = {k: Counter() for k in ('ips', 'ports', 'services', 'binaries')}
        self.labels = Counter()
        self.phases = Counter()

    def change(self, e, sign):
        c, k = self.counts, e['kind']
        c['events'] += sign
        c[k] += sign
        self.labels[e['label']] += sign
        self.phases[e['phase']] += sign
        if k in ('tcp_connect_attempt', 'tcp_send'):
            for key, val in (('ips', e['dst_ip']), ('ports', e['dst_port']), ('services', e['destination_service'])):
                if val is not None:
                    self.sets[key][val] += sign
                    if self.sets[key][val] == 0:
                        del self.sets[key][val]
            c[e['destination_class']] += sign
            c['socket_missing'] += sign * (not e['dst_ip'] or e['dst_port'] is None)
            if e['edge_eligible']:
                c['edge_eligible'] += sign
                c['edge_deviation'] += sign * e['edge_deviation']
        if k == 'tcp_send':
            c['bytes_missing'] += sign * (e['bytes_requested'] is None)
            c['bytes'] += sign * (e['bytes_requested'] or 0)
        if k == 'process_exec':
            if e['binary']:
                self.sets['binaries'][e['binary']] += sign
                if self.sets['binaries'][e['binary']] == 0:
                    del self.sets['binaries'][e['binary']]
            base = PurePosixPath(e['binary'] or '').name
            c['shell'] += sign * (base in SHELLS)
            c['net_tool'] += sign * (base in NET_TOOLS)
        if k == 'file_read_permission':
            c['file_return_missing'] += sign * (e['kernel_return'] is None)
            c['file_allowed'] += sign * (e['kernel_return'] == 0)
            c['file_denied'] += sign * (e['kernel_return'] is not None and e['kernel_return'] < 0)

    def add(self, e):
        self.q.append(e)
        self.change(e, 1)

    def expire(self, start):
        while self.q and self.q[0]['ts'] < start:
            self.change(self.q.popleft(), -1)

    def features(self, w):
        c = self.counts
        b = None if c['bytes_missing'] else c['bytes']
        f = {
            'event_count': c['events'], 'tcp_attempt_count': c['tcp_connect_attempt'], 'tcp_attempt_rate': c['tcp_connect_attempt'] / w,
            'tcp_send_count': c['tcp_send'], 'tcp_send_rate': c['tcp_send'] / w,
            'bytes_requested_sum': b, 'bytes_requested_rate': None if b is None else b / w,
            'distinct_destination_ips': len(self.sets['ips']), 'distinct_destination_ports': len(self.sets['ports']),
            'distinct_destination_services': len(self.sets['services']), 'service_destination_count': c['service'],
            'node_destination_count': c['node'], 'other_destination_count': c['other'], 'unresolved_destination_count': c['unresolved'],
            'process_exec_count': c['process_exec'], 'process_exit_count': c['process_exit'], 'exec_rate': c['process_exec'] / w,
            'distinct_exec_binaries': len(self.sets['binaries']), 'shell_exec_count': c['shell'], 'network_tool_exec_count': c['net_tool'],
            'sensitive_file_permission_count': c['file_read_permission'],
            'file_return_allowed_count': None if c['file_return_missing'] else c['file_allowed'],
            'file_return_denied_count': None if c['file_return_missing'] else c['file_denied'],
            'tcp_socket_missing_count': c['socket_missing'], 'tcp_send_bytes_missing_count': c['bytes_missing'],
        }
        check(set(f) == set(FEATURES), 'Feature contract mismatch')
        return f


def window_rows(events, start, end, configs, run_id, pod_uid):
    states = {}
    for name, cfg in configs.items():
        w, s = cfg['history_seconds'], cfg['step_seconds']
        first = ((start + w * NS + s * NS - 1) // (s * NS)) * s * NS
        states[name] = {'a': Aggregate(), 'end': first, 'w': w, 's': s}

    def emit(name, state):
        a, t, w = state['a'], state['end'], state['w']
        a.expire(t - w * NS)
        if not a.counts['events']:
            return None
        label = 'attack' if a.labels['attack'] else 'unknown' if a.labels['unknown'] else 'normal'
        f = a.features(w)
        return {'config': name, 'run_id': run_id, 'pod_uid': pod_uid, 'start_ns': t - w * NS, 'end_ns': t,
                **f, '_label': label, '_normal': a.labels['normal'], '_attack': a.labels['attack'], '_unknown': a.labels['unknown'],
                '_phase_counts': {k: v for k, v in a.phases.items() if v},
                '_raw_refs': [[e['raw_file'], e['raw_line']] for e in (a.q[0], a.q[-1])],
                '_first_ns': a.q[0]['ts'], '_last_ns': a.q[-1]['ts'],
                '_edge_eligible': a.counts['edge_eligible'], '_edge_deviation': a.counts['edge_deviation'] if a.counts['edge_eligible'] else None}

    previous = None
    for e in events:
        check(previous is None or e['ts'] >= previous, 'Window input is not sorted')
        previous = e['ts']
        check(start <= e['ts'] < end, 'Event outside evaluation interval')
        for name, state in states.items():
            while state['end'] <= e['ts'] and state['end'] <= end:
                row = emit(name, state)
                if row:
                    yield row
                state['end'] += state['s'] * NS
            if state['end'] <= end:
                state['a'].add(e)
    for name, state in states.items():
        while state['end'] <= end:
            row = emit(name, state)
            if row:
                yield row
            state['end'] += state['s'] * NS


class ParquetRows:
    def __init__(self, path, schema):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.writer = pq.ParquetWriter(path, schema, compression='zstd', use_dictionary=True)
        self.schema, self.buffer, self.count = schema, [], 0

    def add(self, row):
        self.buffer.append(row)
        self.count += 1
        if len(self.buffer) >= 2048:
            self.flush()

    def flush(self):
        if self.buffer:
            self.writer.write_table(pa.Table.from_pylist(self.buffer, schema=self.schema))
            self.buffer.clear()

    def close(self):
        self.flush()
        self.writer.close()


def feature_schema():
    meta = [('sample_id', pa.string()), ('run_id', pa.string()), ('pod_uid', pa.string()), ('start_ns', pa.int64()), ('end_ns', pa.int64())]
    floats = {'tcp_attempt_rate', 'tcp_send_rate', 'exec_rate', 'bytes_requested_rate'}
    return pa.schema(meta + [(k, pa.float64() if k in floats else pa.int64()) for k in FEATURES])


def label_schema():
    return pa.schema([('sample_id', pa.string()), ('label', pa.string()), ('normal_events', pa.int64()), ('attack_events', pa.int64()), ('unknown_events', pa.int64()), ('common_support', pa.bool_())])


def canonical(record, native, top, run_id, line):
    check(record['event_type'] == native['kind'], 'Raw/normalized event type mismatch')
    for key, value in [('timestamp', native['timestamp']), ('pod_uid', native['pod_uid']), ('binary', native['binary']), ('exec_id', native['exec_id'])]:
        check(record.get(key) == value, f'Raw/normalized {key} mismatch at {run_id}:{line}')
    if record.get('socket') is not None:
        check(record['socket'] == native['socket'], 'Raw/normalized socket mismatch')
    if record.get('bytes_requested') is not None:
        check(record['bytes_requested'] == native['bytes_requested'], 'Raw/normalized byte mismatch')
    sock = native['socket'] or {}
    src, dst = ip(sock.get('saddr')), ip(sock.get('daddr'))
    port = sock.get('dport')
    service, cls = top.destination(dst, port) if native['kind'].startswith('tcp_') else (None, None)
    role = top.source_roles.get(native['pod_uid'])
    eligible = bool(role and service)
    # Native metadata only. No receipt-derived field enters this object.
    result = {
        'canonical_schema_version': 1, 'run_id': run_id, 'timestamp_utc': utc(ns_time(native['timestamp'])),
        'timestamp_original': native['timestamp'], 'timestamp_ns': ns_time(native['timestamp']),
        'event_type': native['kind'], 'node': native['node'] or record.get('node'), 'namespace': native['namespace'],
        'pod': native['pod'], 'pod_uid': native['pod_uid'], 'workload': native['workload'],
        'container': native['container'], 'container_id': native['container_id'], 'container_pid': native['container_pid'],
        'binary': native['binary'], 'pid': native['pid'], 'exec_id': native['exec_id'], 'parent_exec_id': native['parent_exec_id'],
        'cwd': native['cwd'], 'arguments': native['arguments'], 'policy': native['policy'], 'function': native['function'],
        'socket': {'src_ip': src, 'src_port': sock.get('sport'), 'dst_ip': dst, 'dst_port': port} if native['socket'] else None,
        'destination_service': service, 'destination_class': cls, 'source_service_role': role,
        'declared_edge_eligible': eligible, 'declared_edge_deviation': bool(eligible and (role, service) not in top.allowed),
        'bytes_requested': native['bytes_requested'], 'bytes_requested_source': 'raw_int_arg' if native['bytes_requested'] is not None else None,
        'file_path': native['file_path'], 'kernel_return': native['kernel_return'],
        'source_schema_version': record['schema_version'], 'raw_file': record['raw_file'], 'raw_line': record['raw_line'],
        'normalized_line': line,
    }
    check(result['pod_uid'], 'Missing Pod UID; refusing to merge identities')
    return result


def process_run(case, output, protocol, memory):
    started = time.perf_counter()
    run = LAB / 'runs' / case['run_id']
    manifest = read_json(run / 'manifest.json')
    top = Topology(run)
    marks, begin, end = phase_bounds(run, manifest)
    times = [t for t, _ in marks]
    quality = read_json(run / 'quality.json')
    check(quality.get('agent_state_unchanged') and not any(quality.get('collector_stderr', {}).values()) and not quality.get('quality', {}).get('invalid_record'), 'Capture health check failed')
    loss_deltas = capture_metrics(run)
    for name in ('policies-before.json', 'policies-after.json'):
        policy_names = {item['metadata']['name'] for item in read_json(run / name)['items']}
        check({'boutique-tcp-connect', 'boutique-file-read'} <= policy_names, 'Required tracing policy missing')
    temp = output / '_work' / case['run_id']
    temp.mkdir(parents=True, exist_ok=False)
    db = sqlite3.connect(temp / 'index.sqlite')
    db.execute('PRAGMA journal_mode=OFF')
    db.execute('PRAGMA synchronous=OFF')
    db.execute('PRAGMA cache_size=-24576')
    db.execute('CREATE TABLE raw (file TEXT, line INTEGER, data TEXT, used INTEGER DEFAULT 0, PRIMARY KEY(file,line)) WITHOUT ROWID')
    db.execute('CREATE TABLE events (pod TEXT, ts INTEGER, data TEXT)')
    counts, labels, raw_counts, raw_other, coverage = Counter(), Counter(), Counter(), Counter(), Counter()
    schema_counts, member_hashes, input_norm_labels = Counter(), {}, Counter()
    ground = output / 'ground-truth/events' / (run.name + '.ndjson.gz')
    canon_path = output / 'canonical' / (run.name + '.ndjson.gz')
    norm_seen = False
    preview = []
    with gz_lines(canon_path) as canon_out, gz_lines(ground) as gt_out:
        with tarfile.open(run / 'dataset.tar.gz', mode='r|gz') as archive:
            names = set()
            for member in archive:
                check(member.name not in names, 'Duplicate archive member')
                names.add(member.name)
                if not member.isfile():
                    continue
                f, digest = archive.extractfile(member), hashlib.sha256()
                if member.name.startswith('raw/') and member.name.endswith('.ndjson'):
                    check(not norm_seen, 'Raw members must precede normalized stream')
                    batch = []
                    for number, line in enumerate(f, 1):
                        digest.update(line)
                        raw = json.loads(line)
                        native = raw_info(raw)
                        if native:
                            ns_time(native['timestamp'])
                            raw_counts[native['kind']] += 1
                            batch.append((member.name, number, js(native)))
                            if len(batch) >= 2000:
                                db.executemany('INSERT INTO raw(file,line,data) VALUES(?,?,?)', batch)
                                batch.clear()
                                memory.sample()
                        else:
                            key = next((k for k in raw if k.startswith('process_')), 'other')
                            raw_other[key] += 1
                    if batch:
                        db.executemany('INSERT INTO raw(file,line,data) VALUES(?,?,?)', batch)
                    db.commit()
                elif member.name == 'normalized.ndjson':
                    norm_seen = True
                    event_batch = []
                    for number, line in enumerate(f, 1):
                        digest.update(line)
                        r = json.loads(line)
                        check(r['run_id'] == run.name and r['event_type'] in KINDS and r['label'] in ('normal', 'attack', 'unknown'), 'Unsupported normalized record')
                        native_row = db.execute('SELECT data,used FROM raw WHERE file=? AND line=?', (r['raw_file'], r['raw_line'])).fetchone()
                        check(native_row is not None and native_row[1] == 0, 'Missing or duplicated raw reference')
                        native = json.loads(native_row[0])
                        c = canonical(r, native, top, run.name, number)
                        db.execute('UPDATE raw SET used=1 WHERE file=? AND line=?', (r['raw_file'], r['raw_line']))
                        canon_out.write((js(c) + '\n').encode('utf-8'))
                        ts = c['timestamp_ns']
                        idx = bisect.bisect_right(times, ts) - 1
                        phase = marks[idx][1] if idx >= 0 else 'setup'
                        if ts >= end:
                            phase = 'finalize'
                        # Legacy timestamp parsing truncated to microseconds; flag only true phase discrepancies.
                        check(phase == r['phase'], f'Phase mismatch {run.name}:{number}: {phase}/{r["phase"]}')
                        gt = {'normalized_line': number, 'raw_file': r['raw_file'], 'raw_line': r['raw_line'], 'label': r['label'],
                              'phase': phase, 'evidence': r.get('evidence'), 'operation_id': r.get('operation_id'),
                              'label_version': r['label_version'], 'scenario_id': r['scenario_id'], 'source_schema_version': r['schema_version']}
                        gt_out.write((js(gt) + '\n').encode('utf-8'))
                        counts[r['event_type']] += 1
                        labels[r['label']] += 1
                        schema_counts[str(r['schema_version'])] += 1
                        if c['event_type'] == 'tcp_send':
                            coverage['tcp_send_total'] += 1
                            coverage['tcp_send_bytes_present'] += c['bytes_requested'] is not None
                            coverage['bytes_enriched_from_raw'] += r.get('bytes_requested') is None and c['bytes_requested'] is not None
                        if begin <= ts < end:
                            coverage['evaluation_events'] += 1
                            input_norm_labels[r['label']] += 1
                            e = {'ts': ts, 'kind': c['event_type'], 'dst_ip': (c['socket'] or {}).get('dst_ip'),
                                 'dst_port': (c['socket'] or {}).get('dst_port'), 'destination_service': c['destination_service'],
                                 'destination_class': c['destination_class'], 'binary': c['binary'], 'bytes_requested': c['bytes_requested'],
                                 'kernel_return': c['kernel_return'], 'edge_eligible': c['declared_edge_eligible'], 'edge_deviation': c['declared_edge_deviation'],
                                 'raw_file': r['raw_file'], 'raw_line': r['raw_line'], 'phase': phase, 'label': r['label']}
                            event_batch.append((c['pod_uid'], ts, js(e)))
                        if len(preview) < 2 or (r['label'] == 'attack' and len(preview) < 5):
                            preview.append({'canonical': c, 'ground_truth': gt})
                        if number % 2000 == 0:
                            db.executemany('INSERT INTO events VALUES(?,?,?)', event_batch)
                            event_batch.clear()
                            db.commit()
                            memory.sample()
                    if event_batch:
                        db.executemany('INSERT INTO events VALUES(?,?,?)', event_batch)
                    db.commit()
                else:
                    for block in iter(lambda: f.read(1024 * 1024), b''):
                        digest.update(block)
                    if member.name.startswith('raw/') and member.name.endswith('.stderr'):
                        check(member.size == 0, 'Non-empty capture stderr')
                member_hashes[member.name] = digest.hexdigest()
    check(norm_seen, 'Archive has no normalized stream')
    historical = read_json(run / 'archive-integrity.json')
    expected_hashes = historical.get('member_sha256', historical.get('members', {}))
    # Archive versions use member_sha256 or members; every available member digest is checked.
    if not expected_hashes:
        expected_hashes = next((v for k, v in historical.items() if isinstance(v, dict) and 'normalized.ndjson' in v), {})
    check(bool(expected_hashes), 'No historical member hashes')
    for name, expected in expected_hashes.items():
        if isinstance(expected, dict):
            expected = expected.get('sha256')
        check(member_hashes.get(name) == expected, f'Historical member hash mismatch {run.name}/{name}')
    check(dict(counts) == quality['events_by_type'] and dict(labels) == quality['events_by_label'], 'Normalized counts changed')
    raw_only = Counter()
    with gz_lines(output / 'quarantine/raw-only' / (run.name + '.ndjson.gz')) as f:
        for file, line, data in db.execute('SELECT file,line,data FROM raw WHERE used=0 ORDER BY file,line'):
            native = json.loads(data)
            raw_only[native['kind']] += 1
            f.write((js({'raw_file': file, 'raw_line': line, 'label': 'unknown', 'native': native}) + '\n').encode('utf-8'))
    db.execute('DROP TABLE raw')
    db.execute('CREATE INDEX event_order ON events(pod,ts)')
    db.commit()
    summaries = {k: {'rows': 0, 'labels': Counter(), 'common_support_labels': Counter(), 'event_memberships': 0, 'mixed_label_rows': 0, 'mixed_phase_rows': 0, 'omitted_empty_grid_points': 0} for k in protocol['windows']}
    writers, labels_out, explore_out = {}, {}, {}
    for cfg in protocol['windows']:
        writers[cfg] = ParquetRows(output / f'windows/{cfg}/{case["split"]}/{run.name}.parquet', feature_schema())
        labels_out[cfg] = ParquetRows(output / f'ground-truth/windows/{cfg}/{case["split"]}/{run.name}.parquet', label_schema())
        explore_out[cfg] = ParquetRows(output / f'exploratory/edges/{cfg}/{case["split"]}/{run.name}.parquet', pa.schema([('sample_id', pa.string()), ('declared_edge_eligible_count', pa.int64()), ('declared_edge_deviation_count', pa.int64())]))
    qa, reservoirs, rng = defaultdict(list), Counter(), random.Random(protocol['qa_seed'])
    boundary_qa = {}
    common_candidates = {cfg: {} for cfg in protocol['windows']}
    pods = [p[0] for p in db.execute('SELECT DISTINCT pod FROM events ORDER BY pod')]
    for pod in pods:
        events = (json.loads(data) for data, in db.execute('SELECT data FROM events WHERE pod=? ORDER BY ts,rowid', (pod,)))
        for row in window_rows(events, begin, end, protocol['windows'], run.name, pod):
            cfg = row['config']
            sample_id = hashlib.sha256(f'{run.name}|{pod}|{cfg}|{row["end_ns"]}'.encode()).hexdigest()[:32]
            feature_row = {k: row[k] for k in feature_schema().names if k != 'sample_id'}
            feature_row['sample_id'] = sample_id
            writers[cfg].add(feature_row)
            common = row['start_ns'] >= begin and row['end_ns'] >= ((begin + 30 * NS + 10 * NS - 1) // (10 * NS)) * 10 * NS and row['end_ns'] % (10 * NS) == 0
            if common:
                common_candidates[cfg][sample_id] = (pod, row['end_ns'])
            labels_out[cfg].add({'sample_id': sample_id, 'label': row['_label'], 'normal_events': row['_normal'], 'attack_events': row['_attack'], 'unknown_events': row['_unknown'], 'common_support': common})
            explore_out[cfg].add({'sample_id': sample_id, 'declared_edge_eligible_count': row['_edge_eligible'], 'declared_edge_deviation_count': row['_edge_deviation']})
            s = summaries[cfg]
            s['rows'] += 1
            s['labels'][row['_label']] += 1
            s['event_memberships'] += row['event_count']
            s['mixed_label_rows'] += sum(row[k] > 0 for k in ('_normal', '_attack', '_unknown')) > 1
            s['mixed_phase_rows'] += len(row['_phase_counts']) > 1
            key = (cfg, row['_label'])
            reservoirs[key] += 1
            example = {'sample_id': sample_id, 'config': cfg, 'run_id': run.name, 'pod_uid': pod, 'start_utc': utc(row['start_ns']), 'end_utc': utc(row['end_ns']),
                       'label': row['_label'], 'label_counts': {k[1:]: row[k] for k in ('_normal', '_attack', '_unknown')}, 'phase_counts': row['_phase_counts'],
                       'first_and_last_raw_refs_only': row['_raw_refs'], 'first_event_ns': row['_first_ns'], 'last_event_ns': row['_last_ns'], 'features': {k: row[k] for k in FEATURES}}
            if len(row['_phase_counts']) > 1:
                boundary_key = (cfg, tuple(sorted(row['_phase_counts'])))
                boundary_qa.setdefault(boundary_key, example)
            bucket = qa[key]
            if len(bucket) < 10:
                bucket.append(example)
            else:
                n = rng.randrange(reservoirs[key])
                if n < 10:
                    bucket[n] = example
        memory.sample()
    common_keys = set.intersection(*(set(v.values()) for v in common_candidates.values()))
    for cfg in protocol['windows']:
        writers[cfg].close()
        labels_out[cfg].close()
        explore_out[cfg].close()
        ground_path = output / f'ground-truth/windows/{cfg}/{case["split"]}/{run.name}.parquet'
        original = pq.read_table(ground_path).to_pylist()
        ground_path.unlink()
        replacement = ParquetRows(ground_path, label_schema())
        for gt in original:
            gt['common_support'] = common_candidates[cfg].get(gt['sample_id']) in common_keys
            if gt['common_support']:
                summaries[cfg]['common_support_labels'][gt['label']] += 1
            replacement.add(gt)
        replacement.close()
        w, s = (protocol['windows'][cfg][k] for k in ('history_seconds', 'step_seconds'))
        first = ((begin + w * NS + s * NS - 1) // (s * NS)) * s * NS
        grid = max(0, (end - first) // (s * NS) + 1)
        summaries[cfg]['omitted_empty_grid_points'] = len(pods) * grid - summaries[cfg]['rows']
        summaries[cfg]['pod_uids_with_evaluation_events'] = len(pods)
    examples = {v['sample_id']: v for bucket in qa.values() for v in bucket}
    examples.update({v['sample_id']: v for v in boundary_qa.values()})
    for example in examples.values():
        events = [json.loads(row[0]) for row in db.execute('SELECT data FROM events WHERE pod=? AND ts>=? AND ts<? ORDER BY ts,rowid',
                  (example['pod_uid'], ns_time(example['start_utc']), ns_time(example['end_utc'])))]
        verify_example(events, example)
        example['independent_naive_replay_passed'] = True
    write_json(output / 'previews' / (run.name + '.json'), {'events': preview, 'windows': list(examples.values())})
    report = {'run_id': run.name, 'case_id': case['case_id'], 'split': case['split'], 'events': counts, 'labels': labels, 'source_schemas': schema_counts,
              'evaluation_start_ns': begin, 'evaluation_end_ns': end, 'evaluation_labels': input_norm_labels,
              'coverage': coverage, 'raw_supported_events': raw_counts, 'raw_unselected_events': raw_other,
              'raw_only_events': raw_only, 'historical_member_hashes_verified': True, 'service_mapping_before_after_stable': top.mapping_stable,
              'windows': summaries, 'idle_windows_materialized': False, 'elapsed_seconds': round(time.perf_counter() - started, 3),
              'rss_peak_sampled_mib': round(memory.peak / 1024**2, 2), 'loss_counter_deltas': loss_deltas,
              'qa_windows_independently_replayed': len(examples), 'qa_boundary_windows': len(boundary_qa)}
    write_json(output / 'reports/runs' / (run.name + '.json'), report)
    db.close()
    # Only this newly created per-run scratch directory is removed.
    check(temp.resolve().parent == (output / '_work').resolve(), 'Unsafe scratch path')
    shutil.rmtree(temp)
    return report


def training_baseline(output, protocol):
    result = {}
    for cfg in protocol['windows']:
        values = {k: [] for k in FEATURES}
        rows, run_ids = 0, []
        for p in sorted((output / f'windows/{cfg}/train').glob('*.parquet')):
            labels = pq.read_table(output / f'ground-truth/windows/{cfg}/train/{p.name}').to_pylist()
            run_ids.append(p.stem)
            pos = 0
            for batch in pq.ParquetFile(p).iter_batches(batch_size=2048):
                for row in batch.to_pylist():
                    gt = labels[pos]
                    pos += 1
                    check(gt['sample_id'] == row['sample_id'], 'Train label alignment failed')
                    if gt['label'] != 'normal':
                        continue
                    rows += 1
                    for k in FEATURES:
                        if row[k] is not None:
                            values[k].append(row[k])
        stats = {}
        for k, v in values.items():
            v.sort()
            def quant(q):
                if not v:
                    return None
                position = (len(v) - 1) * q
                lo, hi = math.floor(position), math.ceil(position)
                return v[lo] * (hi - position) + v[hi] * (position - lo) if lo != hi else v[lo]
            stats[k] = {'non_null': len(v), 'missing': rows - len(v), 'min': v[0] if v else None,
                        'median': quant(.5), 'p95': quant(.95), 'p99': quant(.99), 'max': v[-1] if v else None}
        result[cfg] = {'fit_split': 'train', 'fit_label': 'normal', 'fit_run_ids': run_ids, 'rows': rows, 'features': stats,
                       'detection_thresholds_chosen': False}
    write_json(output / 'baseline/train-normal-statistics.json', result)
    return result


def validate(output):
    registry_rows = read_json(output / 'run-registry.json')
    seen = set()
    counts = Counter()
    for c in registry_rows:
        check(c['run_id'] not in seen, 'Run in multiple splits')
        seen.add(c['run_id'])
        for cfg in ('T10', 'R5', 'R10', 'R30'):
            p = output / f'windows/{cfg}/{c["split"]}/{c["run_id"]}.parquet'
            f = pq.ParquetFile(p)
            check(set(f.schema_arrow.names) == set(feature_schema().names), 'Non-allowlisted feature columns')
            ground = iter(pq.read_table(output / f'ground-truth/windows/{cfg}/{c["split"]}/{p.name}').to_pylist())
            local = set()
            for b in f.iter_batches(batch_size=2048):
                for r in b.to_pylist():
                    gt = next(ground)
                    check(r['sample_id'] == gt['sample_id'] and r['sample_id'] not in local, 'Duplicate or misaligned sample')
                    local.add(r['sample_id'])
                    check(r['run_id'] == c['run_id'] and r['end_ns'] > r['start_ns'], 'Invalid sample identity')
                    check(r['event_count'] == gt['normal_events'] + gt['attack_events'] + gt['unknown_events'], 'Label count mismatch')
                    expected = 'attack' if gt['attack_events'] else 'unknown' if gt['unknown_events'] else 'normal'
                    check(gt['label'] == expected and r['event_count'] > 0, 'Label precedence or idle assumption failed')
                    check(r['event_count'] == r['tcp_attempt_count'] + r['tcp_send_count'] + r['process_exec_count'] + r['process_exit_count'] + r['sensitive_file_permission_count'], 'Event accounting failed')
                    counts[cfg] += 1
            check(next(ground, None) is None, 'Extra ground truth rows')
    baseline = read_json(output / 'baseline/train-normal-statistics.json')
    train = {r['run_id'] for r in registry_rows if r['split'] == 'train'}
    check(all(set(v['fit_run_ids']) == train and v['fit_label'] == 'normal' for v in baseline.values()), 'Non-train baseline fit')
    return {'passed': True, 'checked_rows': counts, 'run_count': len(seen), 'feature_count': len(FEATURES), 'ground_truth_separate': True,
            'scope': 'Data preparation integrity; not detector performance'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('audit', 'build', 'validate'))
    parser.add_argument('--output', type=Path, default=LAB / 'derived/gd5-prep-v1')
    parser.add_argument('--case', help='Single case smoke run, cannot be certified as full cohort')
    args = parser.parse_args()
    output = args.output.resolve()
    protocol = yaml.safe_load((HERE / 'preparation-protocol.yaml').read_text(encoding='utf-8'))
    if args.command == 'validate':
        print(js(validate(output)))
        return
    if args.command == 'audit':
        check(not output.exists(), 'Output exists; choose another output path')
        output.mkdir(parents=True)
        cases, inputs = registry(protocol, output)
        write_json(output / 'audit-summary.json', {'passed': True, 'cases': len(cases), 'input_files_hashed': len(inputs), 'split_sizes': dict(Counter(c['split'] for c in cases))})
        print(js(read_json(output / 'audit-summary.json')))
        return
    check(not output.exists(), 'Output exists; choose a fresh version/output path (history is immutable)')
    output.mkdir(parents=True)
    started = time.perf_counter()
    memory = Memory(protocol['peak_rss_limit_mib'])
    code = source_hash()
    write_json(output / 'pipeline-provenance.json', {'code': code, 'python': sys.version, 'pyarrow': pa.__version__, 'yaml': yaml.__version__, 'psutil': psutil.__version__, 'protocol': protocol})
    cases, inputs = registry(protocol, output)
    write_json(output / 'feature-allowlist.json', {'primary': list(FEATURES), 'metadata': ['sample_id', 'run_id', 'pod_uid', 'start_ns', 'end_ns'], 'exploratory_excluded_from_primary': list(EXPLORATORY), 'never_fit_whole_table': True})
    write_json(output / 'event-schema.json', {'canonical_schema_version': 1, 'event_types': KINDS, 'timestamp_unit': 'UTC epoch nanoseconds int64', 'source_versions': [4, 5, 6], 'labels': 'Separate sidecar joined by normalized_line/raw reference', 'raw_mapping': 'Exactly one normalized row to unique raw_file/raw_line; raw-only quarantined'})
    reports = []
    selected = [c for c in cases if not args.case or c['case_id'] == args.case]
    check(selected, 'Unknown case')
    for i, case in enumerate(selected, 1):
        print(f'[{i}/{len(selected)}] {case["case_id"]} {case["run_id"]}', flush=True)
        r = process_run(case, output, protocol, memory)
        reports.append(r)
        print(js({'events': sum(r['events'].values()), 'raw_only': r['raw_only_events'], 'seconds': r['elapsed_seconds'], 'peak_mib': r['rss_peak_sampled_mib']}), flush=True)
    totals, labels = Counter(), Counter()
    for r in reports:
        totals.update(r['events'])
        labels.update(r['labels'])
    full = not bool(args.case)
    if full:
        check(sum(totals.values()) == protocol['expected_events'] and dict(labels) == protocol['expected_labels'], 'Cohort totals mismatch')
    memory.sample()
    baseline = training_baseline(output, protocol)
    memory.sample()
    validation = validate(output) if full else {'passed': False, 'reason': 'Single-case smoke output; not full cohort'}
    check(code == source_hash(), 'Pipeline changed during execution')
    changed = [rel for rel, digest in inputs.items() if sha(LAB / rel) != digest]
    check(not changed, f'Historical input mutated: {changed}')
    raw_only = Counter()
    for r in reports:
        raw_only.update(r['raw_only_events'])
    validation['raw_only_requires_feature_gate'] = bool(raw_only)
    validation['passed'] = bool(validation['passed'] and not raw_only)
    write_json(output / 'reports/quality-report.json', {**validation, 'full_cohort': full, 'original_inputs_unchanged': True, 'original_member_hashes_verified': True,
               'events': totals, 'labels': labels, 'raw_only_events': raw_only, 'rss_peak_sampled_mib': round(memory.peak / 1024**2, 2),
               'elapsed_seconds': round(time.perf_counter() - started, 3), 'idle_windows_materialized': False,
               'fpr_scope': 'Event-bearing eligible windows only; not all operating time',
               'detector_trained': False, 'thresholds_chosen': False, 'test_detector_scores_computed': False})
    write_json(output / 'dataset-manifest.json', {'protocol_id': protocol['protocol_id'], 'status': 'prepared' if full and not raw_only else 'smoke_only' if not full else 'needs_raw_only_review',
               'run_count': len(reports), 'event_count': sum(totals.values()), 'labels': labels, 'window_counts': {cfg: sum(r['windows'][cfg]['rows'] for r in reports) for cfg in protocol['windows']},
               'input_checksums': 'input-checksums.json', 'pipeline_provenance': 'pipeline-provenance.json', 'quality_report': 'reports/quality-report.json'})
    shutil.copyfile(HERE / 'preparation-protocol.yaml', output / 'preparation-protocol.yaml')
    feature_doc = '# Danh mục feature GĐ5 v1\n\nW là history_seconds; S là step_seconds. Mỗi hàng thuộc một Pod UID trong một run. Các ID chỉ để join; chỉ cột trong primary allowlist được làm X.\n\n| Cột | Ý nghĩa |\n| --- | --- |\n'
    feature_doc += ''.join(f'| {k} | {v} |\n' for k, v in FEATURES.items())
    feature_doc += '\nNguồn: native kernel event và snapshot của chính run. Giá trị 0 mô tả số sự kiện quan sát được; không mô tả mọi hoạt động kernel. Mọi feature đều có trên schema 4/5/6 sau khi bổ sung byte từ raw.\n\nHai cột cạnh khai báo nằm ở exploratory riêng: coverage source role của Pod tạm không đủ để dùng làm feature chính. Không biến nguồn không xác định thành cạnh bị cấm.\n'
    (output / 'feature-catalog.md').write_text(feature_doc, encoding='utf-8')
    (output / 'DATASET-CARD.md').write_text(f'''# Dataset GĐ5 v1

Trạng thái: {read_json(output / 'dataset-manifest.json')['status']}. Đầu vào gồm {len(reports)} run; {sum(totals.values()):,} sự kiện. Đây là bộ dữ liệu chuẩn bị, chưa có điểm detector.

- Cohort chính: 24 case khóa theo batch, năm case kế thừa và 19 case mới. Split theo vòng 1/2/3: train/validation/test, mỗi tập tám run; sáu cặp S4/S5 giữ cùng tập.
- Canonical: một dòng cho mỗi normalized row, trỏ về raw_file/raw_line; ground truth ở sidecar riêng. Thứ tự canonical giữ normalized_line, chưa được sắp toàn cục theo thời gian; replay phải sắp timestamp_ns trong từng run/Pod. Bảng window đã được tính bằng dòng thời gian sắp đúng.
- Feature: {len(FEATURES)} cột primary; X không gồm metadata/nhãn/receipt. canonical giữ arguments để truy vết, không dùng nguyên canonical làm X. Có thể còn thiên lệch actor/binary/workload dù đã loại tên actor trực tiếp.
- Cửa sổ: T10 W10/S10; R5 W5/S1; R10 W10/S1; R30 W30/S1, đơn vị giây, UTC [t-W,t). Nhãn lịch sử attack khi chứa event attack, nếu không thì unknown khi chứa unknown; còn lại normal. Không đổi unknown hàng loạt.
- Chỉ xuất cửa sổ có sự kiện; chưa chứng minh đầy đủ idle nên không tạo hàng zero. FPR về sau phải nêu phạm vi event-bearing windows. Có bằng chứng health trước/sau và loss counters, không coi đó là chứng minh quan sát hoàn hảo mọi hoạt động.
- common_support chọn đúng giao Pod/mốc chấm điểm giữa bốn cấu hình, sau khi đủ lịch sử 30 giây, trên lưới 10 giây. Nhãn có thể khác vì W khác; không so trực tiếp window recall rồi kết luận tốt hơn. Đánh giá detector cần thêm mức sự kiện/lượt tấn công và độ trễ.
- Baseline là thống kê train-normal, chưa chọn ngưỡng. Không train mô hình hoặc chấm detector trên test. Tóm tắt cohort đã được xem trước nên không gọi test là blind test.
- Hạn chế: ba lượt/kịch bản; rounds w1/w2/w1; actor tạm; không đầy đủ syscall/L7; TCP entry không cho biết thành công; bytes_requested không phải byte đã truyền; file policy giới hạn đường dẫn; không suy rộng sang production.
- Raw-only được giữ riêng với nhãn unknown; nếu khác rỗng, trạng thái cần review và chưa nghiệm thu feature bị ảnh hưởng.
- Artifact QA: reports/quality-report.json, reports/runs/, previews/, feature-catalog.md. Kiểm checksum bằng SHA256SUMS; tái lập bằng pipeline và preparation-protocol.yaml đi kèm provenance.
''', encoding='utf-8')
    preview_rows = []
    for p in sorted((output / 'previews').glob('*.json')):
        windows = read_json(p)['windows']
        if windows:
            preview_rows.append(windows[0])
    write_json(output / 'previews/quick-start.json', preview_rows)
    checksums = {p.relative_to(output).as_posix(): sha(p) for p in sorted(output.rglob('*')) if p.is_file() and '_work' not in p.parts and p.name != 'SHA256SUMS'}
    (output / 'SHA256SUMS').write_text(''.join(f'{v}  {k}\n' for k, v in checksums.items()), encoding='utf-8')
    print(js(read_json(output / 'dataset-manifest.json')), flush=True)


if __name__ == '__main__':
    main()
