"""Bounded lab Kubernetes operations and UID-conditional policy rollback."""
import json,subprocess,time,uuid
from pathlib import Path

HERE=Path(__file__).resolve().parent
NS='boutique'
OWNER='lab.kernel-notes.io/owner'
SUBJECT='lab.kernel-notes.io/subject'
OPTIN='lab.kernel-notes.io/allow-quarantine'


def need(ok,msg):
    if not ok:raise ValueError(msg)


def k(*args,body=None,timeout=30):
    p=subprocess.run(['k3s','kubectl',*args],input=None if body is None else json.dumps(body),text=True,capture_output=True,timeout=timeout)
    if p.returncode:raise RuntimeError(p.stderr.strip() or p.stdout.strip())
    return p.stdout


def get(*args):return json.loads(k(*args,'-o','json'))
def save(path,value):
    temporary=path.with_name('.'+path.name+'.'+uuid.uuid4().hex+'.tmp')
    try:
        temporary.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8');temporary.replace(path)
    finally:
        if temporary.exists():temporary.unlink()


def wait_lab_cleanup(timeout=120):
    start=time.monotonic();seen=set()
    while True:
        pods=get('-n',NS,'get','pods')['items']
        remaining=[p for p in pods if p['metadata'].get('labels',{}).get('experiment-run') or p['metadata'].get('labels',{}).get('app')=='loadgenerator']
        seen.update(p['metadata']['uid'] for p in remaining)
        need(get('-n',NS,'get','deploy','loadgenerator')['spec']['replicas']==0,'Loadgenerator is not scaled to zero')
        if not remaining:return {'passed':True,'waited_seconds':time.monotonic()-start,'terminating_uids_observed':sorted(seen),'observed_ns':time.time_ns()}
        need(time.monotonic()-start<timeout,'Temporary Pods remain after bounded graceful cleanup')
        time.sleep(2)


def pod_ready(pod):
    native={c['name'] for c in pod['spec'].get('initContainers',[]) if c.get('restartPolicy')=='Always'}
    expected=native|{c['name'] for c in pod['spec']['containers']}
    statuses=pod.get('status',{}).get('containerStatuses',[])+[c for c in pod.get('status',{}).get('initContainerStatuses',[]) if c['name'] in native]
    return bool(expected) and not pod['metadata'].get('deletionTimestamp') and expected.issubset({c['name'] for c in statuses}) and all(c.get('ready',False) for c in statuses)


def wait_application_stable(timeout=120):
    start=time.monotonic()
    while True:
        pods=get('-n',NS,'get','pods','-l','app in (checkoutservice,paymentservice)')['items']
        if len(pods)==2 and all(pod_ready(p) for p in pods):return [{'name':p['metadata']['name'],'uid':p['metadata']['uid']} for p in pods]
        need(time.monotonic()-start<timeout,'Application rollout did not settle with two ready non-terminating Pods')
        time.sleep(2)


def target_guard(pod,uid,token):
    m=pod['metadata'];s=pod['spec']
    need(m['namespace']==NS and m['uid']==uid and not m.get('deletionTimestamp'),'Pod UID/namespace/lifetime changed')
    need(m.get('annotations',{}).get(OPTIN)=='true','Pod has not opted into this bounded lab responder')
    need(m.get('labels',{}).get(SUBJECT)==token and bool(token),'Unique subject selector changed')
    need(s.get('serviceAccountName') not in ['checkoutservice','frontend','paymentservice'],'Protected business identity cannot be quarantined')
    need(not s.get('hostNetwork') and not pod.get('metadata',{}).get('ownerReferences'),'Only standalone non-host-network lab subjects are eligible')


def delete_policy(name,uid,owner):
    need(name.startswith('gd6-'),'Refuse unrelated policy name')
    current=get('-n',NS,'get','networkpolicy',name)
    need(current['metadata']['uid']==uid and current['metadata'].get('annotations',{}).get(OWNER)==owner,'Policy ownership/UID differs')
    # Kubernetes API DeleteOptions preconditions protect against name reuse.
    return k('delete','--raw',f'/apis/networking.k8s.io/v1/namespaces/{NS}/networkpolicies/{name}',
             '-f','-',body={'apiVersion':'v1','kind':'DeleteOptions','preconditions':{'uid':uid}})


def quarantine(pod,owner,output,ttl=120,action_gate=None):
    uid=pod['metadata']['uid'];name=pod['metadata']['name'];token=pod['metadata']['labels'][SUBJECT]
    current=get('-n',NS,'get','pod',name);target_guard(current,uid,token)
    peers=get('-n',NS,'get','pods','-l',SUBJECT+'='+token)['items']
    need(len(peers)==1 and peers[0]['metadata']['uid']==uid,'Selector is not unique to the source Pod')
    policy_name='gd6-iso-'+uuid.uuid4().hex[:20]
    body={'apiVersion':'networking.k8s.io/v1','kind':'NetworkPolicy','metadata':{'name':policy_name,'namespace':NS,'annotations':{OWNER:owner}},
          'spec':{'podSelector':{'matchLabels':{SUBJECT:token}},'policyTypes':['Ingress','Egress'],'ingress':[],'egress':[]}}
    if action_gate:action_gate()
    tick=time.time_ns();created=json.loads(k('create','-f','-','-o','json',body=body));ack=time.time_ns()
    lease={'policy_name':policy_name,'policy_uid':created['metadata']['uid'],'owner':owner,'subject_uid':uid,
           'subject_name':name,'subject_token':token,'requested_ns':tick,'ack_ns':ack,'expires_ns':ack+ttl*10**9}
    path=output/(policy_name+'-lease.json')
    try:
        save(path,lease)
        subprocess.run(['systemd-run','--quiet','--collect','--unit='+policy_name+'-rollback','--on-active='+str(ttl)+'s',
                        '--timer-property=AccuracySec=1s','--timer-property=RandomizedDelaySec=0',
                        '/usr/bin/python3',str(HERE/'rollback.py'),str(path)],check=True,capture_output=True,text=True,timeout=15)
        if action_gate:action_gate()
    except BaseException as error:
        delete_policy(policy_name,lease['policy_uid'],owner)
        try:save(output/(policy_name+'-aborted.json'),{'policy_uid':lease['policy_uid'],'rolled_back_ns':time.time_ns(),'error':type(error).__name__+': '+str(error)})
        except OSError:pass
        raise
    return lease
