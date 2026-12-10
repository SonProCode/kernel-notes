"""Shared GD7 helpers: observe the lab condition, Prometheus queries, locks.

Reuses the GD6 Kubernetes helpers (UID-conditional deletes, readiness checks).
Nothing here mutates the cluster.
"""
import fcntl, json, sys, time
from pathlib import Path
from urllib.parse import urlencode

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
MIT = ROOT / 'mitigation'
sys.path[:0] = [str(MIT), str(MIT / 'vendor'), str(MIT / 'frozen-core')]
from gd6_common import NS, OWNER, need, k, get, save, pod_ready  # noqa: E402

RUNS = ROOT / 'runs'
TETRA_OFF_KEY = 'lab.kernel-notes.io/gd7-tetragon-off'
PROM = '/api/v1/namespaces/monitoring/services/monitoring-kube-prometheus-prometheus:http-web/proxy/api/v1/'
MESHED = ('checkoutservice', 'paymentservice')
EXPECTED_ALLOW_RULES = [{'from': [{'source': {'serviceAccounts': ['boutique/checkoutservice']}}],
                         'to': [{'operation': {'ports': ['50051'], 'methods': ['POST'],
                                               'paths': ['/hipstershop.PaymentService/Charge']}}]}]
LOCKS = ['boutique-controls-batch.lock', 'boutique-s0-tetragon.lock']


def lock_lab():
    """Same lock files as GD4/GD6 tools: never run two experiments at once."""
    handles = [open('/run/lock/' + n, 'w') for n in LOCKS]
    for h in handles:
        fcntl.flock(h, fcntl.LOCK_EX | fcntl.LOCK_NB)
    return handles


def prom(kind, **params):
    return json.loads(k('get', '--raw', PROM + kind + '?' + urlencode(params), timeout=60))


def live(items):
    return [p for p in items if not p['metadata'].get('deletionTimestamp')]


def has_sidecar(pod):
    names = {c['name'] for c in pod['spec'].get('containers', [])}
    names |= {c['name'] for c in pod['spec'].get('initContainers', []) if c.get('restartPolicy') == 'Always'}
    return 'istio-proxy' in names


def observe():
    """Read-only snapshot of every switch that defines a GD7 condition."""
    ds = get('-n', 'telemetry', 'get', 'ds', 'tetragon')
    selector = ds['spec']['template']['spec'].get('nodeSelector') or {}
    agents = live(get('-n', 'telemetry', 'get', 'pods', '-l', 'app.kubernetes.io/name=tetragon')['items'])
    istiod = get('-n', 'istio-system', 'get', 'deploy', 'istiod')
    pods = live(get('-n', NS, 'get', 'pods')['items'])
    meshed = {}
    for app in MESHED:
        mine = [p for p in pods if not p['metadata'].get('labels', {}).get('experiment-run') and p['metadata'].get('labels', {}).get('app') == app]
        meshed[app] = {'pods': len(mine), 'sidecar': all(has_sidecar(p) for p in mine) and bool(mine),
                       'ready': all(pod_ready(p) for p in mine) and bool(mine),
                       'uids': [p['metadata']['uid'] for p in mine]}
    app_pods = [p for p in pods if not p['metadata'].get('labels', {}).get('experiment-run')]
    authz = get('-n', NS, 'get', 'authorizationpolicies')['items']
    peer = get('-n', NS, 'get', 'peerauthentications')['items']
    return {
        'observed_ns': time.time_ns(),
        'tetragon': {'ds_uid': ds['metadata']['uid'], 'off_selector': selector.get(TETRA_OFF_KEY) == 'true',
                     'node_selector': selector, 'agents': len(agents),
                     'agents_ready': sum(pod_ready(p) for p in agents),
                     'tracing_policies': sorted(p['metadata']['name'] for p in
                                                get('-n', NS, 'get', 'tracingpoliciesnamespaced')['items'])},
        'istiod': {'uid': istiod['metadata']['uid'], 'replicas': istiod['spec'].get('replicas'),
                   'ready': istiod['status'].get('readyReplicas', 0)},
        'meshed': meshed,
        'guards': [{'kind': p['kind'], 'name': p['metadata']['name'], 'uid': p['metadata']['uid'],
                    'owner': p['metadata'].get('annotations', {}).get(OWNER), 'spec': p['spec']} for p in authz + peer],
        'networkpolicies': [p['metadata']['name'] for p in get('-n', NS, 'get', 'networkpolicies')['items']],
        # Application Pods only: temporary experiment Pods (Locust, actors) are counted separately.
        'boutique_pods': len(app_pods), 'boutique_ready': sum(pod_ready(p) for p in app_pods),
        'experiment_pods': [p['metadata']['name'] for p in pods if p['metadata'].get('labels', {}).get('experiment-run')],
        'loadgenerator_replicas': get('-n', NS, 'get', 'deploy', 'loadgenerator')['spec']['replicas'],
    }


def guards_complete(o):
    allow = [g for g in o['guards'] if g['kind'] == 'AuthorizationPolicy']
    strict = [g for g in o['guards'] if g['kind'] == 'PeerAuthentication']
    return (len(allow) == 1 and len(strict) == 1
            and allow[0]['spec'].get('action') == 'ALLOW' and allow[0]['spec'].get('rules') == EXPECTED_ALLOW_RULES
            and allow[0]['spec'].get('selector') == {'matchLabels': {'app': 'paymentservice'}}
            and strict[0]['spec'] == {'selector': {'matchLabels': {'app': 'paymentservice'}}, 'mtls': {'mode': 'STRICT'}})


def classify(o):
    """Map an observation to C0/C1/C2 (C3 = C2 + live responder started by the run)."""
    tet_on = not o['tetragon']['off_selector'] and o['tetragon']['agents'] == 2 and o['tetragon']['agents_ready'] == 2 \
        and len(o['tetragon']['tracing_policies']) == 2
    tet_off = o['tetragon']['off_selector'] and o['tetragon']['agents'] == 0
    mesh_on = all(m['sidecar'] for m in o['meshed'].values()) and o['istiod']['ready'] >= 1 and guards_complete(o)
    mesh_off = not any(m['sidecar'] for m in o['meshed'].values()) and not o['guards'] \
        and o['istiod']['replicas'] == 0
    if tet_off and mesh_off:
        return 'C0'
    if tet_on and mesh_off:
        return 'C1'
    if tet_on and mesh_on:
        return 'C2'
    return 'mixed'


def quiet_lab(o):
    """Preconditions shared by every switch and every measurement run."""
    need(o['loadgenerator_replicas'] == 0, 'Original loadgenerator must be 0')
    need(not o['experiment_pods'], 'Experiment Pods remain: ' + ', '.join(o['experiment_pods']))
    need(not o['networkpolicies'], 'Unexpected NetworkPolicy present')
    need(o['boutique_pods'] == 11 and o['boutique_ready'] == 11, 'Boutique is not 11/11 Ready')
