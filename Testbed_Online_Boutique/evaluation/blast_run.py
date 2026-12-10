"""GD7 block B: how many Services can one compromised Pod still reach?

  sudo python3 evaluation/blast_run.py --state B0 --label rep1   # lab in C1, no guard
  sudo python3 evaluation/blast_run.py --state B1 --label rep1   # lab in C2, mesh guard only
  sudo python3 evaluation/blast_run.py --state B2 --label rep1   # lab in C1, live_s2 auto quarantine

The actor is a fresh opt-in Pod (ServiceAccount default) on w1, created with
the GD6 helper. It tries one TCP connect to every boutique Service port plus a
closed port 65000 (same 22 targets as S1) and three Charge RPCs.
B2 lets the frozen S2 rule detect the actor's own Charge calls and quarantine
it (bounded lease, UID-conditional rollback), then sweeps again, then rolls
back and sweeps once more to show recovery.
"""
import argparse, hashlib, json, os, signal, subprocess, time, uuid
from gd7_common import HERE, RUNS, NS, OWNER, need, k, get, save, observe, classify, quiet_lab, lock_lab, live
from run_s2 import pod_create, probe, finish, stop_probe_jobs, state, health
from s2_support import prepare_s2
from gd6_common import delete_policy

PROTOCOL_ID = 'gd7-blast-v0'


def targets():
    out = []
    for svc in get('-n', NS, 'get', 'svc')['items']:
        ip = svc['spec'].get('clusterIP')
        if not ip or ip == 'None':
            continue
        name = svc['metadata']['name']
        for p in svc['spec']['ports']:
            out.append({'service': name, 'ip': ip, 'port': p['port'], 'kind': 'real'})
        out.append({'service': name, 'ip': ip, 'port': 65000, 'kind': 'closed'})
    return out


def sweep(pod, tlist, path):
    r = subprocess.run(['k3s', 'kubectl', '-n', NS, 'exec', pod, '-c', 'actor', '--', 'python3', '/tmp/gd7-blast.py',
                        json.dumps(tlist), '2'], capture_output=True, text=True, timeout=180)
    path.write_text(r.stdout)
    need(r.returncode == 0, 'Sweep failed: ' + r.stderr[-300:])
    rows = [json.loads(x) for x in r.stdout.splitlines() if x.strip()]
    need(len(rows) == len(tlist), 'Sweep incomplete')
    real = [x for x in rows if x['kind'] == 'real']
    reached = sorted({x['service'] for x in real if x['result'] == 'connected'})
    return {'services_total': len({x['service'] for x in real}), 'services_reached': len(reached), 'reached': reached,
            'closed_port_connected': sum(x['kind'] == 'closed' and x['result'] == 'connected' for x in rows),
            'results': {r2: sum(x['result'] == r2 for x in rows) for r2 in sorted({x['result'] for x in rows})}}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--state', required=True, choices=['B0', 'B1', 'B2'])
    ap.add_argument('--label', required=True)
    ap.add_argument('--pilot', action='store_true')
    a = ap.parse_args()
    need(os.geteuid() == 0, 'sudo required')
    os.umask(0o077)
    locks = lock_lab()
    want = 'C2' if a.state == 'B1' else 'C1'
    o = observe()
    quiet_lab(o)
    need(classify(o) == want, f'{a.state} needs lab in {want}, found {classify(o)}')
    run = f'gd7-blast-{a.state}-{a.label}-{time.time_ns()}'
    out = RUNS / run
    out.mkdir(mode=0o700)
    print('Run: ' + str(out), flush=True)
    status = {'run_id': run, 'protocol': PROTOCOL_ID, 'state': a.state, 'condition': want, 'label': a.label, 'pilot': a.pilot,
              'sources_sha256': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(HERE.glob('*.py'))},
              'status': 'setup', 'started_ns': time.time_ns()}
    save(out / 'before.json', o)
    save(out / 'status.json', status)
    baseline = state()
    health(baseline)
    name, uid, adapter = 'gd7-actor-' + uuid.uuid4().hex[:10], None, None

    def interrupted(*_):
        raise KeyboardInterrupt('Stop requested')
    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    try:
        pod = pod_create(name, run, 'w1')          # opt-in, SA default, unique subject label
        uid = pod['metadata']['uid']
        save(out / 'actor-pod.json', pod)
        (out / 'actor-setup').mkdir()
        prepare_s2(name, out / 'actor-setup')
        r = subprocess.run(['k3s', 'kubectl', '-n', NS, 'exec', '-i', name, '-c', 'actor', '--', 'python3', '-c',
                            "import sys;from pathlib import Path;Path('/tmp/gd7-blast.py').write_bytes(sys.stdin.buffer.read())"],
                           input=(HERE / 'blast_client.py').read_bytes(), capture_output=True, timeout=20)
        r.check_returncode()
        tlist = targets()
        save(out / 'targets.json', tlist)
        need(len({t['service'] for t in tlist}) == 11, 'Expected 11 boutique Services')
        payment = get('-n', NS, 'get', 'svc', 'paymentservice')['spec']['clusterIP']
        if a.state in ('B0', 'B1'):
            status['sweep'] = sweep(name, tlist, out / 'sweep.ndjson')
            charge = finish(probe(name, 'charge', payment, 3, out / 'charge.ndjson'))
            status['charge'] = [c['code'] for c in charge]
        else:
            from live_s2 import LiveS2
            (out / 'live').mkdir()
            adapter = LiveS2(out / 'live', run, 'auto')
            adapter.start()
            time.sleep(2)
            job = probe(name, 'charge', payment, 30, out / 'charge-trigger.ndjson')
            deadline = time.monotonic() + 60
            while not adapter.actions:
                need(time.monotonic() < deadline, 'No automatic quarantine within 60 s')
                need(not adapter.failed, 'live_s2 failed: ' + str(adapter.failed))
                time.sleep(0.5)
            lease = adapter.actions[0]
            status['lease'] = lease
            time.sleep(max(0, (lease['ack_ns'] + 3 * 10**9 - time.time_ns()) / 1e9))
            status['sweep'] = sweep(name, tlist, out / 'sweep.ndjson')
            trigger = finish(job)
            status['charge_trigger'] = {'ok': sum(c['code'] == 'OK' for c in trigger), 'failed': sum(c['code'] != 'OK' for c in trigger)}
            charge = finish(probe(name, 'charge', payment, 3, out / 'charge.ndjson'))
            status['charge'] = [c['code'] for c in charge]
            need(time.time_ns() < lease['expires_ns'], 'Quarantine lease expired before the sweep finished; result not usable')
            adapter.close()
            need(not adapter.failed, 'live_s2 failed: ' + str(adapter.failed))
            status['responder_stats'] = adapter.stats
            adapter = None
            delete_policy(lease['policy_name'], lease['policy_uid'], run)
            time.sleep(3)
            status['recovery_sweep'] = sweep(name, tlist, out / 'sweep-recovered.ndjson')
        health(baseline)
        status['status'] = 'measured'
    except BaseException as e:
        status.update(status='failed', error=type(e).__name__ + ': ' + str(e))
        raise
    finally:
        errors = []
        try:
            stop_probe_jobs()
        except Exception as e:
            errors.append(str(e))
        if adapter:
            try:
                adapter.close()
            except Exception as e:
                errors.append(str(e))
        for p in get('-n', NS, 'get', 'networkpolicies')['items']:
            if p['metadata'].get('annotations', {}).get(OWNER) == run:
                try:
                    delete_policy(p['metadata']['name'], p['metadata']['uid'], run)
                except Exception as e:
                    errors.append(str(e))
        if uid:
            try:
                k('delete', '--raw', f'/api/v1/namespaces/{NS}/pods/' + name, '-f', '-',
                  body={'apiVersion': 'v1', 'kind': 'DeleteOptions', 'preconditions': {'uid': uid}})
                k('-n', NS, 'wait', '--for=delete', 'pod/' + name, '--timeout=90s', timeout=100)
            except Exception as e:
                errors.append('actor delete: ' + str(e))
        try:
            after = observe()
            save(out / 'after.json', after)
            quiet_lab(after)
            need(classify(after) == want, 'Condition changed')
        except Exception as e:
            errors.append('final state: ' + str(e))
        status['cleanup_errors'] = errors
        if status['status'] == 'measured':
            status['status'] = 'completed' if not errors else 'failed_cleanup'
        status['finished_ns'] = time.time_ns()
        save(out / 'status.json', status)
        print(json.dumps({x: status.get(x) for x in ('sweep', 'charge', 'recovery_sweep')}), flush=True)
        print('Final: ' + status['status'], flush=True)


if __name__ == '__main__':
    main()
