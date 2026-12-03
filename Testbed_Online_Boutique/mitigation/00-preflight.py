"""Read-only GD6 lab inventory. Does not apply policy or start workloads."""
import json,os,subprocess,time
from datetime import datetime,timezone
from pathlib import Path

LAB=Path(__file__).resolve().parent.parent


def command(*args):
    r=subprocess.run(['k3s','kubectl',*args],capture_output=True,text=True,timeout=30)
    if r.returncode:raise RuntimeError('kubectl read failed: '+r.stderr.strip())
    return r.stdout


def k(*args):return json.loads(command(*args,'-o','json'))


def pod(p):
    statuses=p.get('status',{}).get('containerStatuses',[])
    return {'name':p['metadata']['name'],'uid':p['metadata']['uid'],'namespace':p['metadata']['namespace'],
            'labels':p['metadata'].get('labels',{}),'node':p['spec'].get('nodeName'),'service_account':p['spec'].get('serviceAccountName'),
            'phase':p.get('status',{}).get('phase'),'ready':bool(statuses) and all(c['ready'] for c in statuses),
            'containers':[{'name':c['name'],'image_id':c.get('imageID'),'restarts':c.get('restartCount',0)} for c in statuses],
            'resource_requests_limits':{c['name']:c.get('resources',{}) for c in p['spec']['containers']}}


def collect():
    nodes=k('get','nodes')['items'];pods=k('-n','boutique','get','pods')['items']
    agents=k('-n','telemetry','get','pods','-l','app.kubernetes.io/name=tetragon')['items']
    load=k('-n','boutique','get','deployment','loadgenerator');policies=k('-n','boutique','get','networkpolicies')['items']
    services=k('-n','boutique','get','services')['items'];errors=[]
    node_info=[{'name':n['metadata']['name'],'conditions':{c['type']:c['status'] for c in n['status']['conditions']},
                'capacity':n['status']['capacity'],'allocatable':n['status']['allocatable'],'kubelet_version':n['status']['nodeInfo']['kubeletVersion']} for n in nodes]
    if len(nodes)!=3:errors.append('Expected three nodes')
    for n in node_info:
        if n['conditions'].get('Ready')!='True' or any(n['conditions'].get(c)=='True' for c in ['MemoryPressure','DiskPressure','PIDPressure']):errors.append('Unhealthy node: '+n['name'])
    app=[pod(p) for p in pods if p['metadata'].get('labels',{}).get('app')!='loadgenerator']
    if any(not p['ready'] for p in app):errors.append('An application pod is not ready')
    if len(agents)!=2 or any(not pod(p)['ready'] for p in agents):errors.append('Expected two healthy Tetragon agents')
    if load['spec'].get('replicas',0)!=0:errors.append('Background loadgenerator is active')
    if any(p['metadata'].get('labels',{}).get('experiment-run') for p in pods):errors.append('An experiment pod remains active')
    for role in ['checkoutservice','paymentservice']:
        matching=[p for p in app if p['labels'].get('app')==role]
        if len(matching)!=1:errors.append('Expected one '+role+' pod')
    checkout=[p for p in app if p['labels'].get('app')=='checkoutservice']
    if checkout and checkout[0]['service_account']!='checkoutservice':errors.append('Checkout ServiceAccount differs from frozen identity policy')
    top=command('top','nodes','--no-headers')
    return {'checked_at_vm_utc':datetime.now(timezone.utc).isoformat(),'ready_for_pilot':not errors,'errors':errors,
            'scope':'Read-only preparation; not mitigation acceptance','networkpolicy_enforcement_verified':False,'istio_compatibility_and_capacity_verified':False,
            'nodes':node_info,'application_pods':app,'tetragon_agents':[pod(p) for p in agents],
            'loadgenerator_replicas':load['spec'].get('replicas',0),'existing_networkpolicies':[{'metadata':{k:v for k,v in p['metadata'].items() if k in ['name','namespace','uid','labels','annotations']},'spec':p['spec']} for p in policies],
            'boutique_services':[{'name':s['metadata']['name'],'selector':s['spec'].get('selector'),'ports':s['spec']['ports'],'cluster_ip':s['spec'].get('clusterIP')} for s in services],
            'kubectl_top_nodes':top,'istio_security_api_resources':command('api-resources','--api-group=security.istio.io','-o','name')}


if __name__=='__main__':
    if os.geteuid()!=0:raise SystemExit('Run on lab-cp with sudo python3 mitigation/00-preflight.py')
    os.umask(0o077);report=collect();out=LAB/'runs'/('gd6-preflight-'+time.strftime('%Y%m%dT%H%M%SZ',time.gmtime())+'-'+str(os.getpid()))
    out.mkdir(mode=0o700);report['remote_record']=str(out/'preflight.json')
    (out/'preflight.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report));raise SystemExit(not report['ready_for_pilot'])
