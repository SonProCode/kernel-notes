"""Supplementary real-API tests after the main pilot, never during a cohort."""
import fcntl,json,os,signal,subprocess,time,uuid
from pathlib import Path
from gd6_common import HERE,NS,OWNER,SUBJECT,OPTIN,need,k,get,save,quarantine,delete_policy
from run_s2 import pod_create,probe,finish,state
from s2_support import prepare_s2
from live_s2 import LiveS2

if __name__=='__main__':
    need(os.geteuid()==0,'sudo required')
    def interrupted(*args):raise KeyboardInterrupt('Stop requested')
    signal.signal(signal.SIGTERM,interrupted);signal.signal(signal.SIGINT,interrupted)
    lock=open('/run/lock/boutique-controls-batch.lock','w');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    need(get('-n',NS,'get','deploy','loadgenerator')['spec']['replicas']==0,'Another experiment is active')
    need(not get('-n',NS,'get','netpol')['items'],'Expected clean policy baseline')
    run='gd6-guards-'+str(time.time_ns());out=HERE.parent/'runs'/run;out.mkdir(mode=0o700);base=state();src=None;adapter=None;policy=None
    try:
        name='gd6-optout-'+uuid.uuid4().hex[:10];src=pod_create(name,run,'w2')
        k('-n',NS,'patch','pod',name,'--type=json','-p',json.dumps([
            {'op':'test','path':'/metadata/uid','value':src['metadata']['uid']},
            {'op':'replace','path':'/metadata/annotations/lab.kernel-notes.io~1allow-quarantine','value':'false'}]))
        src=get('-n',NS,'get','pod',name);save(out/'source-pod.json',src);setup=out/'setup';setup.mkdir();prepare_s2(name,setup)
        adapter=LiveS2(out,run,'auto');adapter.start();time.sleep(2)
        ip=get('-n',NS,'get','svc','paymentservice')['spec']['clusterIP'];r=finish(probe(name,'charge',ip,5,out/'optout-source.ndjson'))
        time.sleep(2);adapter.close();need(not adapter.failed and adapter.stats['violations']>0 and not adapter.actions,'Opt-out scope guard did not abstain correctly')
        need(all(x['code']=='OK' for x in r),'Opt-out probe connectivity changed')
        need(all(x['action']=='abstain_outside_optin_scope' for x in [json.loads(s) for s in (out/'decisions.ndjson').read_text().splitlines()]),'Unexpected opted-out action')
        old=src;k('-n',NS,'delete','pod',name,'--wait=true');src=pod_create(name,run,'w2')
        rejected=False
        try:quarantine(old,run,out)
        except ValueError as error:rejected='UID' in str(error)
        need(rejected and not get('-n',NS,'get','netpol')['items'],'Stale Pod UID not rejected before action')
        token=uuid.uuid4().hex;need(not get('-n',NS,'get','pods','-l',SUBJECT+'='+token)['items'],'TTL fixture would select a real Pod')
        policy=json.loads(k('create','-f','-','-o','json',body={'apiVersion':'networking.k8s.io/v1','kind':'NetworkPolicy','metadata':{'name':'gd6-ttl-'+uuid.uuid4().hex[:12],'namespace':NS,'annotations':{OWNER:run}},
             'spec':{'podSelector':{'matchLabels':{SUBJECT:token}},'policyTypes':['Egress'],'egress':[]}}));save(out/'ttl-policy.json',policy)
        bad_delete_rejected=False
        try:k('delete','--raw',f'/apis/networking.k8s.io/v1/namespaces/{NS}/networkpolicies/'+policy['metadata']['name'],'-f','-',body={'apiVersion':'v1','kind':'DeleteOptions','preconditions':{'uid':str(uuid.uuid4())}})
        except RuntimeError as error:bad_delete_rejected='Conflict' in str(error)
        need(bad_delete_rejected,'API accepted wrong UID precondition')
        lease={'policy_name':policy['metadata']['name'],'policy_uid':policy['metadata']['uid'],'owner':run};path=out/'ttl-lease.json';save(path,lease)
        start=time.time_ns();subprocess.run(['systemd-run','--quiet','--collect','--unit='+policy['metadata']['name'],'--on-active=5s','/usr/bin/python3',str(HERE/'rollback.py'),str(path)],check=True,capture_output=True,timeout=15)
        deadline=time.monotonic()+25
        while any(p['metadata']['uid']==policy['metadata']['uid'] for p in get('-n',NS,'get','netpol')['items']):
            need(time.monotonic()<deadline,'Independent TTL reaper did not remove policy');time.sleep(1)
        need((out/'ttl-lease-expired.json').exists(),'TTL deletion was not recorded by independent reaper')
        save(out/'acceptance.json',{'passed':True,'optout_alerts_but_no_action':True,'optout_rpc_successes':len(r),'stale_source_uid_rejected':True,'wrong_policy_uid_api_delete_rejected':True,'independent_ttl_expiry_verified':True,'ttl_observed_ms':(time.time_ns()-start)/1e6})
    finally:
        if adapter and not adapter.stop.is_set():adapter.close()
        if policy and any(p['metadata']['uid']==policy['metadata']['uid'] for p in get('-n',NS,'get','netpol')['items']):delete_policy(policy['metadata']['name'],policy['metadata']['uid'],run)
        if src:
            p=get('-n',NS,'get','pod',src['metadata']['name']);need(p['metadata']['uid']==src['metadata']['uid'],'Guard cleanup UID differs');k('-n',NS,'delete','pod',p['metadata']['name'],'--wait=true')
        need(state()==base,'Guard smoke changed application state')
    print('Guard run: '+str(out),flush=True)
