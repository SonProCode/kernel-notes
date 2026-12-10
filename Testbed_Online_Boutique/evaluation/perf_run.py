"""One GD7 block-P measurement run under the condition the lab is already in.

  sudo python3 evaluation/perf_run.py --condition C2 --label pilot --pilot

The script never switches conditions (use conditions.py). It refuses to run if
the live lab does not match --condition (C3 = C2 lab + live_s2 in watch mode).
Load: a temporary copy of the original loadgenerator image with the GD4
metadata-only Locust wrapper, fixed seed, pinned to w1. The original
loadgenerator Deployment stays at 0 and is never edited.
"""
import argparse, copy, hashlib, json, os, resource, signal, subprocess, sys, time
from gd7_common import (HERE, ROOT, RUNS, NS, need, k, get, save, observe, classify, quiet_lab, lock_lab, prom, live)
import perf_summary as ps

PROTOCOL_ID = 'gd7-perf-v0'
WRAPPER = ROOT / 'experiments' / 's4' / 'locust_wrapper.py'
NODE_CPU = '1 - avg by (instance) (rate(node_cpu_seconds_total{mode="idle"}[1m]))'
NODE_MEM = 'node_memory_MemTotal_bytes - node_memory_MemAvailable_bytes'
EXCL = 'container!="",container!="POD",pod!~"gd7-locust-.*"'
QUERIES = {
    'node_cpu_ratio': NODE_CPU,
    'node_mem_used_bytes': NODE_MEM,
    'ns_cpu_cores': f'sum by (namespace) (rate(container_cpu_usage_seconds_total{{{EXCL}}}[1m]))',
    'ns_mem_bytes': f'sum by (namespace) (container_memory_working_set_bytes{{{EXCL}}})',
    'boutique_container_cpu_cores': f'sum by (container) (rate(container_cpu_usage_seconds_total{{namespace="boutique",{EXCL}}}[1m]))',
    'boutique_container_mem_bytes': f'sum by (container) (container_memory_working_set_bytes{{namespace="boutique",{EXCL}}})',
    'locust_cpu_cores': 'sum(rate(container_cpu_usage_seconds_total{namespace="boutique",pod=~"gd7-locust-.*",container!="",container!="POD"}[1m]))',
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--condition', required=True, choices=['C0', 'C1', 'C2', 'C3'])
    ap.add_argument('--label', required=True, help='e.g. rep1, pilot')
    ap.add_argument('--users', type=int, default=10)
    ap.add_argument('--seed', type=int, default=42)
    ap.add_argument('--settle', type=int, default=120)
    ap.add_argument('--warmup', type=int, default=300)
    ap.add_argument('--measure', type=int, default=600)
    ap.add_argument('--cooldown', type=int, default=120)
    ap.add_argument('--pilot', action='store_true', help='Tool check; never counted in results')
    a = ap.parse_args()
    need(os.geteuid() == 0, 'sudo required')
    need(a.users in (10, 30), 'Protocol allows 10 (L1) or 30 (L2) users')
    os.umask(0o077)
    locks = lock_lab()
    base = 'C2' if a.condition == 'C3' else a.condition
    before = observe()
    quiet_lab(before)
    need(classify(before) == base, f'Lab is {classify(before)}, not {base}; switch with conditions.py first')

    run = f'gd7-perf-{a.condition}-{a.label}-{time.time_ns()}'
    out = RUNS / run
    out.mkdir(mode=0o700)
    print('Run: ' + str(out), flush=True)
    sources = {p.name: sha(p) for p in sorted(HERE.glob('*.py'))}
    sources['experiments/s4/locust_wrapper.py'] = sha(WRAPPER)
    status = {'run_id': run, 'protocol': PROTOCOL_ID, 'condition': a.condition, 'label': a.label, 'pilot': a.pilot,
              'users': a.users, 'spawn_rate': 1, 'seed': a.seed, 'loadgen_node': 'w1',
              'durations_s': {'settle': a.settle, 'warmup': a.warmup, 'measure': a.measure, 'cooldown': a.cooldown},
              'sources_sha256': sources, 'status': 'setup', 'timeline': {}, 'started_ns': time.time_ns()}
    save(out / 'before.json', before)
    save(out / 'status.json', status)
    labels = {'experiment-run': run}
    loadname, config = 'gd7-locust-' + str(os.getpid()), 'gd7-code-' + str(os.getpid())
    created, collectors, handles, adapter = [], [], [], None

    def mark(name):
        status['timeline'][name] = time.time_ns()
        save(out / 'status.json', status)
        print(name, flush=True)

    def healthy():
        o = observe()
        need(o['boutique_ready'] == 11, 'Boutique Pod not Ready during run')
        need(classify(o) == base, 'Condition changed during run')
        if adapter:
            need(not adapter.failed, 'live_s2 failed: ' + str(adapter.failed))

    def pause(seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            healthy()
            time.sleep(min(30, max(0, end - time.monotonic())))

    def interrupted(*_):
        raise KeyboardInterrupt('Stop requested')
    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    try:
        mark('settle_start')
        pause(a.settle)
        original = get('-n', NS, 'get', 'deploy', 'loadgenerator')
        cm = {'apiVersion': 'v1', 'kind': 'ConfigMap', 'metadata': {'name': config, 'namespace': NS, 'labels': labels},
              'data': {'locust_wrapper.py': WRAPPER.read_text(encoding='utf-8')}}
        k('create', '-f', '-', body=cm)
        created.append(('configmap', config))
        template = copy.deepcopy(original['spec']['template'])
        template['metadata'] = {'labels': {**labels, 'app': loadname}}
        template['spec']['automountServiceAccountToken'] = False
        template['spec']['nodeSelector'] = {'lab.slot': 'w1'}
        template['spec']['terminationGracePeriodSeconds'] = 15
        template['spec'].setdefault('volumes', []).append({'name': 'gd7-code', 'configMap': {'name': config}})
        main_c = next(c for c in template['spec']['containers'] if c['name'] == 'main')
        main_c['command'] = ['locust']
        main_c['args'] = ['-f', '/gd7/locust_wrapper.py', '--host=http://frontend:80', '--headless',
                          f'--users={a.users}', '--spawn-rate=1', '--stop-timeout=3']
        main_c.setdefault('env', []).extend([{'name': 'PYTHONUNBUFFERED', 'value': '1'},
                                             {'name': 'PYTHONDONTWRITEBYTECODE', 'value': '1'},
                                             {'name': 'GD4_LOCUST_SEED', 'value': str(a.seed)}])
        main_c.setdefault('volumeMounts', []).append({'name': 'gd7-code', 'mountPath': '/gd7', 'readOnly': True})
        dep = {'apiVersion': 'apps/v1', 'kind': 'Deployment', 'metadata': {'name': loadname, 'namespace': NS, 'labels': labels},
               'spec': {'replicas': 1, 'selector': {'matchLabels': {'app': loadname}}, 'template': template}}
        save(out / 'locust-deployment.json', dep)
        k('create', '-f', '-', body=dep)
        created.append(('deployment', loadname))
        k('-n', NS, 'rollout', 'status', 'deployment/' + loadname, '--timeout=180s', timeout=190)
        pod = live(get('-n', NS, 'get', 'pods', '-l', 'app=' + loadname)['items'])[0]
        need(pod['spec']['nodeName'] == 'lab-w1', 'Locust not on w1')
        status['locust_pod'] = {'name': pod['metadata']['name'], 'uid': pod['metadata']['uid'],
                                'image_id': pod['status']['containerStatuses'][0]['imageID']}
        log = open(out / 'locust.log', 'w')
        err = open(out / 'locust.stderr', 'w')
        handles += [log, err]
        collectors.append(subprocess.Popen(['k3s', 'kubectl', '-n', NS, 'logs', pod['metadata']['name'], '-c', 'main', '-f'],
                                           stdout=log, stderr=err))
        deadline = time.monotonic() + 120
        while 'All users spawned' not in (out / 'locust.log').read_text():
            need(time.monotonic() < deadline, 'Locust did not spawn users')
            time.sleep(1)
        mark('spawned')
        if a.condition == 'C3':
            from live_s2 import LiveS2
            (out / 'live').mkdir()
            adapter = LiveS2(out / 'live', run, 'watch')
            adapter.start()
            mark('responder_started')
        mark('warmup_start')
        pause(a.warmup)
        if base != 'C0':
            # v1.2: the gate is Tetragon's own per-policy counter in Prometheus.
            # Reading the agent's container log (v1/v1.1) gave false negatives:
            # kubelet rotates that log every few minutes, so --since=60s could
            # return nothing (C1 rep2 failed with lab-w2=0 while Prometheus
            # shows 60-80 boutique-tcp-connect events/s on lab-w2). The log
            # count is still recorded, for information only.
            rates = {}
            r = prom('query', query='sum by (node) (rate(tetragon_policy_events_total{policy="boutique-tcp-connect"}[1m]))')
            for series in r['data']['result']:
                rates[series['metric'].get('node')] = float(series['value'][1])
            status['tetragon_policy_events_per_s'] = rates
            counts = {}
            for agent in live(get('-n', 'telemetry', 'get', 'pods', '-l', 'app.kubernetes.io/name=tetragon')['items']):
                try:
                    text = k('-n', 'telemetry', 'logs', agent['metadata']['name'], '-c', 'export-stdout', '--since=60s', timeout=60)
                    counts[agent['spec']['nodeName']] = text.count('"boutique-tcp-connect"')
                except Exception as e:
                    counts[agent['spec']['nodeName']] = 'error: ' + type(e).__name__
            status['tetragon_events_last_60s'] = counts
            need(len(rates) == 2 and all(v > 0 for v in rates.values()), 'Tetragon is on but no boutique-tcp-connect events in Prometheus')
        usage0 = resource.getrusage(resource.RUSAGE_SELF), resource.getrusage(resource.RUSAGE_CHILDREN)
        mark('measure_start')
        pause(a.measure)
        mark('measure_end')
        usage1 = resource.getrusage(resource.RUSAGE_SELF), resource.getrusage(resource.RUSAGE_CHILDREN)
        if adapter:
            adapter.close()
            status['responder'] = {'stats': adapter.stats, 'error': adapter.failed,
                                   'self_cpu_s_in_measure': (usage1[0].ru_utime + usage1[0].ru_stime) - (usage0[0].ru_utime + usage0[0].ru_stime),
                                   'max_rss_kib': usage1[0].ru_maxrss,
                                   'note': 'CPU of this runner process incl. the live_s2 threads; kubectl log followers are separate processes'}
            need(not adapter.failed, 'live_s2 failed: ' + str(adapter.failed))
            adapter = None
        start_s, end_s = status['timeline']['measure_start'] / 1e9, status['timeline']['measure_end'] / 1e9
        metrics = {}
        for name, q in QUERIES.items():
            try:
                metrics[name] = prom('query_range', query=q, start=start_s, end=end_s, step=15)
            except Exception as e:
                metrics[name] = {'error': type(e).__name__ + ': ' + str(e)}
        save(out / 'prometheus.json', metrics)
        mark('cooldown_start')
        pause(a.cooldown)
        status['status'] = 'measured'
    except BaseException as e:
        status.update(status='failed', error=type(e).__name__ + ': ' + str(e))
        raise
    finally:
        errors = []
        if adapter:
            try:
                adapter.close()
            except Exception as e:
                errors.append('adapter: ' + str(e))
        for kind, name in sorted(created, key=lambda x: x[0] != 'deployment'):
            try:
                k('-n', NS, 'delete', kind, name, '--ignore-not-found', '--wait=false')
            except Exception as e:
                errors.append(kind + ': ' + str(e))
        deadline = time.monotonic() + 90
        while live(get('-n', NS, 'get', 'pods', '-l', 'experiment-run=' + run)['items']):
            if time.monotonic() > deadline:
                errors.append('temporary Pods remain after 90 s')
                break
            time.sleep(2)
        time.sleep(2)
        for p in collectors:
            p.terminate()
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()
        for h in handles:
            h.close()
        try:
            after = observe()
            save(out / 'after.json', after)
            quiet_lab(after)
            need(classify(after) == base, 'Condition changed')
        except Exception as e:
            errors.append('final state: ' + str(e))
        if (out / 'locust.log').exists() and 'measure_end' in status['timeline']:
            reqs, meta, final = ps.parse_locust((out / 'locust.log').read_text().splitlines())
            summary = ps.summarize_requests(reqs, status['timeline']['measure_start'] / 1e9, status['timeline']['measure_end'] / 1e9)
            summary['locust_meta'] = meta
            if (out / 'prometheus.json').exists():
                summary['resources_mean'] = {n: ps.series_mean(r) if 'error' not in r else r
                                             for n, r in json.loads((out / 'prometheus.json').read_text()).items()}
            save(out / 'summary.json', summary)
            status['failure_ratio'] = summary['failure_ratio']
            if status['status'] == 'measured' and (summary['failure_ratio'] is None or summary['failure_ratio'] > 0.05):
                errors.append('stop rule: request failure ratio above 5 % (or no requests)')
        status['cleanup_errors'] = errors
        if status['status'] == 'measured':
            status['status'] = 'completed' if not errors else 'failed_cleanup'
        status['finished_ns'] = time.time_ns()
        save(out / 'status.json', status)
        print('Final: ' + status['status'], flush=True)


if __name__ == '__main__':
    main()
