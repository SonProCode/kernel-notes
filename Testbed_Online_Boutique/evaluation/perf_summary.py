"""Turn one GD7 perf run (Locust request log + Prometheus ranges) into numbers.

Pure functions, no cluster access, so they can be unit-tested on Windows/Linux.
Percentiles use the nearest-rank method (value at rank ceil(p*n)).
"""
import json, math
from datetime import datetime


def ts(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp()


def nearest_rank(values, p):
    if not values:
        return None
    s = sorted(values)
    return s[max(0, math.ceil(p * len(s)) - 1)]


def parse_locust(lines):
    requests, meta, final = [], None, None
    for line in lines:
        i = line.find('S4REQ ')
        if i >= 0:
            requests.append(json.loads(line[i + 6:]))
            continue
        i = line.find('S4META ')
        if i >= 0:
            meta = json.loads(line[i + 7:])
        i = line.find('S4FINAL ')
        if i >= 0:
            final = json.loads(line[i + 8:])
    return requests, meta, final


def failed(r):
    code = r.get('status_code')
    return bool(r.get('error')) or code is None or not (200 <= code < 400)


def latency_block(rows):
    d = [r['duration_ms'] for r in rows]
    return {'count': len(rows), 'failures': sum(failed(r) for r in rows),
            'p50_ms': nearest_rank(d, .50), 'p95_ms': nearest_rank(d, .95), 'p99_ms': nearest_rank(d, .99)}


def summarize_requests(requests, start, end):
    """Requests whose start lies in [start, end) (UNIX seconds)."""
    rows = [r for r in requests if start <= ts(r['started']) < end]
    out = latency_block(rows)
    out['window_seconds'] = end - start
    out['throughput_rps'] = len(rows) / (end - start) if end > start else None
    out['failure_ratio'] = out['failures'] / len(rows) if rows else None
    out['checkout'] = latency_block([r for r in rows if r['path'].startswith('/cart/checkout')])
    out['by_path'] = {}
    for r in rows:
        key = r['method'] + ' ' + (r['path'] if not r['path'].startswith('/product/') else '/product/*')
        out['by_path'].setdefault(key, []).append(r)
    out['by_path'] = {k: latency_block(v) for k, v in sorted(out['by_path'].items())}
    return out


def series_mean(result):
    """Mean of each Prometheus range series, keyed by its label values."""
    means = {}
    for s in result.get('data', {}).get('result', []):
        vals = [float(v) for _, v in s['values'] if v not in ('NaN', '+Inf', '-Inf')]
        key = ','.join(f'{k}={v}' for k, v in sorted(s['metric'].items())) or 'total'
        means[key] = sum(vals) / len(vals) if vals else None
    return means


def median_range(values):
    v = sorted(x for x in values if x is not None)
    if not v:
        return None
    mid = len(v) // 2
    med = v[mid] if len(v) % 2 else (v[mid - 1] + v[mid]) / 2
    return {'median': med, 'min': v[0], 'max': v[-1], 'n': len(v)}


def overlaps(a, b):
    return a is not None and b is not None and not (a['max'] < b['min'] or b['max'] < a['min'])
