"""Switch the lab between GD7 conditions C0/C1/C2, one bounded step at a time.

  sudo python3 evaluation/conditions.py status
  sudo python3 evaluation/conditions.py goto C1 --check-only   # plan only, no change
  sudo python3 evaluation/conditions.py goto C1

Steps (each saves JSON before/after into runs/gd7-cond-*/):
  tetragon-off  add a nodeSelector no node carries -> agents stop; operator and
                TracingPolicies stay.  tetragon-on removes exactly that key.
  mesh-off      delete the two owned payment guards (UID precondition), restore
                the pre-mesh Deployment templates from the matching setup
                snapshot, then scale istiod to 0 (HPA does not act at 0).
  mesh-on       scale istiod to 1, re-inject with setup_mesh.py
                --reuse-control-plane, then create STRICT + ALLOW guards owned
                by this run (no TTL, same spec as GD6).
Refuses to act when the lab is busy or in a state it does not recognise.
"""
import argparse, json, os, signal, subprocess, sys, time
from gd7_common import (HERE, ROOT, RUNS, MIT, NS, OWNER, TETRA_OFF_KEY, need, k, get, save,
                        observe, classify, quiet_lab, lock_lab, guards_complete, live, pod_ready)
from mesh_policy import authorization, delete
from setup_mesh import restore

ISTIOCTL = MIT / 'bin' / 'istioctl-1.32.1'


def wait(predicate, what, timeout):
    start = time.monotonic()
    while True:
        o = observe()
        if predicate(o):
            return o
        need(time.monotonic() - start < timeout, 'Timed out waiting for ' + what)
        time.sleep(3)


def matching_setup(o, field):
    """Newest completed mesh setup snapshot whose `field` template equals the live Deployments."""
    found = []
    for path in RUNS.glob('gd6-mesh-setup-*/snapshot.json'):
        snap = json.loads(path.read_text())
        if snap.get('status') != 'completed':
            continue
        ok = True
        for name, entry in snap['deployments'].items():
            dep = get('-n', NS, 'get', 'deploy', name)
            ok &= dep['metadata']['uid'] == entry['uid'] and dep['spec']['template'] == entry.get(field)
        if ok:
            found.append((snap['started_ns'], path))
    need(found, 'No completed setup snapshot matches the live Deployment templates (' + field + ')')
    return sorted(found)[-1][1]


def tetragon_off(o, out, check):
    need(not o['tetragon']['node_selector'], 'Tetragon DaemonSet already has a nodeSelector; inspect first')
    need(o['tetragon']['agents'] == 2, 'Expected two agents before switching off')
    if check:
        return 'would add nodeSelector ' + TETRA_OFF_KEY + '=true to ds/tetragon'
    save(out / 'tetragon-ds-before.json', get('-n', 'telemetry', 'get', 'ds', 'tetragon'))
    k('-n', 'telemetry', 'patch', 'ds', 'tetragon', '--type=json', '-p', json.dumps([
        {'op': 'test', 'path': '/metadata/uid', 'value': o['tetragon']['ds_uid']},
        {'op': 'add', 'path': '/spec/template/spec/nodeSelector', 'value': {TETRA_OFF_KEY: 'true'}}]))
    wait(lambda x: x['tetragon']['agents'] == 0, 'agents to stop', 180)
    save(out / 'tetragon-ds-after.json', get('-n', 'telemetry', 'get', 'ds', 'tetragon'))
    return 'tetragon agents stopped'


def tetragon_on(o, out, check):
    need(o['tetragon']['node_selector'] == {TETRA_OFF_KEY: 'true'}, 'Tetragon was not switched off by GD7; refuse')
    if check:
        return 'would remove nodeSelector ' + TETRA_OFF_KEY + ' from ds/tetragon'
    save(out / 'tetragon-ds-before.json', get('-n', 'telemetry', 'get', 'ds', 'tetragon'))
    k('-n', 'telemetry', 'patch', 'ds', 'tetragon', '--type=json', '-p', json.dumps([
        {'op': 'test', 'path': '/metadata/uid', 'value': o['tetragon']['ds_uid']},
        {'op': 'test', 'path': '/spec/template/spec/nodeSelector', 'value': {TETRA_OFF_KEY: 'true'}},
        {'op': 'remove', 'path': '/spec/template/spec/nodeSelector'}]))
    k('-n', 'telemetry', 'rollout', 'status', 'ds/tetragon', '--timeout=240s', timeout=250)
    wait(lambda x: x['tetragon']['agents'] == 2 and x['tetragon']['agents_ready'] == 2, 'agents Ready', 240)
    save(out / 'tetragon-ds-after.json', get('-n', 'telemetry', 'get', 'ds', 'tetragon'))
    return 'tetragon agents Ready'


def mesh_off(o, out, check):
    need(guards_complete(o), 'Payment guards are not the expected STRICT + ALLOW pair; inspect first')
    need(all(m['sidecar'] for m in o['meshed'].values()), 'Sidecars are not on both checkout and payment')
    for g in o['guards']:
        need(g['name'].startswith('gd6-') and (g['owner'] or '').startswith(('gd6-mesh-', 'gd7-cond-')),
             'Guard owner is not a lab run: ' + g['name'])
    snapshot = matching_setup(o, 'installed_template')
    if check:
        return 'would delete ' + ', '.join(g['name'] for g in o['guards']) + '; restore templates from ' + \
            str(snapshot.parent.name) + '; scale istiod 1 -> 0'
    save(out / 'guards-before.json', o['guards'])
    save(out / 'setup-snapshot-used.json', {'path': str(snapshot)})
    for g in o['guards']:
        plural = 'authorizationpolicies' if g['kind'] == 'AuthorizationPolicy' else 'peerauthentications'
        delete(g['kind'].lower(), plural, g['name'], g['uid'], g['owner'])
    restore(json.loads(snapshot.read_text()))
    k('-n', 'istio-system', 'scale', 'deploy/istiod', '--replicas=0')
    wait(lambda x: x['istiod']['ready'] == 0 and not any(m['sidecar'] for m in x['meshed'].values())
         and all(m['ready'] for m in x['meshed'].values()), 'mesh removal', 240)
    return 'mesh removed, istiod scaled to 0'


LOCK_HANDLES = []


def mesh_on(o, out, check, owner):
    need(not o['guards'] and not any(m['sidecar'] for m in o['meshed'].values()), 'Mesh is partly present; inspect')
    need(ISTIOCTL.exists(), 'Missing ' + str(ISTIOCTL))
    snapshot = matching_setup(o, 'original_template')
    if check:
        return 'would scale istiod 0 -> 1; setup_mesh.py --reuse-control-plane ' + snapshot.parent.name + \
            '; create STRICT + ALLOW owned by ' + owner
    k('-n', 'istio-system', 'scale', 'deploy/istiod', '--replicas=1')
    k('-n', 'istio-system', 'rollout', 'status', 'deploy/istiod', '--timeout=180s', timeout=190)
    # setup_mesh.py takes the same lab locks itself: hand them over for its run.
    for h in LOCK_HANDLES:
        h.close()
    LOCK_HANDLES.clear()
    p = subprocess.run([sys.executable, str(MIT / 'setup_mesh.py'), '--istioctl', str(ISTIOCTL),
                        '--reuse-control-plane', str(snapshot)], capture_output=True, text=True, timeout=900)
    (out / 'setup_mesh.stdout').write_text(p.stdout)
    (out / 'setup_mesh.stderr').write_text(p.stderr)
    LOCK_HANDLES.extend(lock_lab())
    need(p.returncode == 0, 'setup_mesh.py failed; see setup_mesh.stderr (it restores templates on failure)')
    strict = json.loads(k('create', '-f', '-', '-o', 'json', body={
        'apiVersion': 'security.istio.io/v1', 'kind': 'PeerAuthentication',
        'metadata': {'name': 'gd6-payment-strict', 'namespace': NS, 'annotations': {OWNER: owner}},
        'spec': {'selector': {'matchLabels': {'app': 'paymentservice'}}, 'mtls': {'mode': 'STRICT'}}}))
    save(out / 'peer-authentication.json', strict)
    authorization(owner, out, ttl=0)
    wait(lambda x: guards_complete(x) and all(m['sidecar'] and m['ready'] for m in x['meshed'].values()),
         'mesh guards', 120)
    return 'mesh + guards installed'


PLAN = {('C2', 'C1'): ['mesh-off'], ('C1', 'C0'): ['tetragon-off'], ('C0', 'C1'): ['tetragon-on'],
        ('C1', 'C2'): ['mesh-on'], ('C2', 'C0'): ['mesh-off', 'tetragon-off'], ('C0', 'C2'): ['tetragon-on', 'mesh-on']}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('action', choices=['status', 'goto'])
    ap.add_argument('target', nargs='?', choices=['C0', 'C1', 'C2'])
    ap.add_argument('--check-only', action='store_true')
    a = ap.parse_args()
    o = observe()
    current = classify(o)
    if a.action == 'status':
        print(json.dumps({'condition': current, **{x: o[x] for x in ('tetragon', 'istiod', 'meshed', 'networkpolicies',
                                                                       'boutique_ready', 'experiment_pods')},
                          'guards': [(g['kind'], g['name'], g['owner']) for g in o['guards']]}, indent=1))
        return
    need(os.geteuid() == 0, 'sudo required')
    need(a.target, 'goto needs C0, C1 or C2')
    need(current != 'mixed', 'Lab is in an unrecognised mixed state; inspect before switching')
    quiet_lab(o)
    LOCK_HANDLES.extend(lock_lab())
    steps = [] if current == a.target else PLAN[(current, a.target)]
    owner = 'gd7-cond-' + str(time.time_ns())
    out = None
    if not a.check_only:
        out = RUNS / owner
        out.mkdir(mode=0o700)
        save(out / 'before.json', o)
        print('Run: ' + str(out), flush=True)

    def interrupted(*_):
        raise KeyboardInterrupt('Stop requested')
    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGINT, interrupted)
    log = {'run_id': owner, 'from': current, 'to': a.target, 'steps': [], 'check_only': a.check_only,
           'started_ns': time.time_ns(), 'status': 'running'}
    try:
        for step in steps:
            o = observe()
            fn = {'tetragon-off': tetragon_off, 'tetragon-on': tetragon_on, 'mesh-off': mesh_off}.get(step)
            msg = fn(o, out, a.check_only) if fn else mesh_on(o, out, a.check_only, owner)
            log['steps'].append({'step': step, 'result': msg, 'done_ns': time.time_ns()})
            print(step + ': ' + msg, flush=True)
        if not a.check_only:
            final = observe()
            save(out / 'after.json', final)
            need(classify(final) == a.target, 'Lab did not reach ' + a.target + ' (now ' + classify(final) + ')')
            quiet_lab(final)
        log['status'] = 'completed'
    except BaseException as e:
        log.update(status='failed', error=type(e).__name__ + ': ' + str(e))
        raise
    finally:
        log['finished_ns'] = time.time_ns()
        if out:
            save(out / 'status.json', log)
        print(('CHECK-ONLY ' if a.check_only else '') + 'Final: ' + log['status'], flush=True)


if __name__ == '__main__':
    main()
