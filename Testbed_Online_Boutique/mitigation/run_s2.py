"""GD6 bounded S2 pilot: L4 allow/deny and 3x collector/watch/auto comparisons."""
import argparse,copy,fcntl,hashlib,json,os,resource,signal,subprocess,sys,time,uuid
from datetime import datetime,timezone
from pathlib import Path
from gd6_common import HERE,NS,OWNER,SUBJECT,OPTIN,need,k,get,save,delete_policy,wait_lab_cleanup
sys.path.insert(0,str(HERE.parent/'experiments'))
from s2_support import prepare_s2
from live_s2 import LiveS2

IMAGE='docker.io/library/python@sha256:2199a62885a12290dc9c5be3ca0681d367576ab7bf037da120e564723292a2f0'
PROBE_JOBS=[]


def pod_create(name,run,node,allowed=False,shopping=False):
    body={'apiVersion':'v1','kind':'Pod','metadata':{'name':name,'namespace':NS,'labels':{'app':'gd6-shopping' if shopping else 'gd6-approved-probe' if allowed else 'gd6-probe','experiment-run':run,SUBJECT:uuid.uuid4().hex},
           'annotations':{OWNER:run,OPTIN:'false' if allowed or shopping else 'true'}},
          'spec':{'automountServiceAccountToken':False,'serviceAccountName':'checkoutservice' if allowed else 'default','restartPolicy':'Never','activeDeadlineSeconds':3600,
           'nodeSelector':{'lab.slot':node},'securityContext':{'runAsUser':10000,'runAsGroup':10000,'fsGroup':10000},'volumes':[{'name':'tmp','emptyDir':{}}],
           'containers':[{'name':'actor','image':IMAGE,'imagePullPolicy':'IfNotPresent','command':['python3','-c','import time; time.sleep(3500)'],
            'volumeMounts':[{'name':'tmp','mountPath':'/tmp'}],'securityContext':{'allowPrivilegeEscalation':False,'readOnlyRootFilesystem':True,'capabilities':{'drop':['ALL']}},
            'resources':{'requests':{'cpu':'20m','memory':'32Mi'},'limits':{'cpu':'500m','memory':'256Mi'}}}]}}
    p=json.loads(k('create','-f','-','-o','json',body=body));k('-n',NS,'wait','--for=condition=Ready','pod/'+name,'--timeout=120s',timeout=130)
    result=subprocess.run(['k3s','kubectl','-n',NS,'exec','-i',name,'-c','actor','--','python3','-c',"import sys;from pathlib import Path;Path('/tmp/gd6-client.py').write_bytes(sys.stdin.buffer.read())"],input=(HERE/'probe_client.py').read_bytes(),capture_output=True,timeout=20);result.check_returncode()
    return get('-n',NS,'get','pod',name)


def probe(pod,kind,ip,count,out,persistent=False):
    out.parent.mkdir(parents=True,exist_ok=True);f=open(out,'w');e=open(out.with_suffix('.stderr'),'w')
    args=['k3s','kubectl','-n',NS,'exec',pod,'-c','actor','--','python3','/tmp/gd6-client.py',kind,'--ip',ip,'--calls',str(count)]
    if persistent:args.append('--persistent')
    try:p=subprocess.Popen(args,stdout=f,stderr=e,text=True)
    except BaseException:f.close();e.close();raise
    result=(p,f,e);PROBE_JOBS.append(result);return result


def stop_probe_jobs():
    for p,f,e in PROBE_JOBS:
        if p.poll() is None:
            p.terminate()
            try:p.wait(timeout=10)
            except subprocess.TimeoutExpired:p.kill();p.wait(timeout=10)
        if not f.closed:f.close()
        if not e.closed:e.close()


def finish(job):
    p,f,e=job
    try:code=p.wait(timeout=150)
    except BaseException:
        p.terminate();p.wait(timeout=10);raise
    finally:f.close();e.close()
    need(code==0,'Probe process failed: '+str(f.name))
    return [json.loads(s) for s in Path(f.name).read_text().splitlines() if s.strip()]


def state():
    pods=get('-n',NS,'get','pods')['items']
    result={}
    for p in pods:
        if p['metadata'].get('labels',{}).get('experiment-run') or p['metadata'].get('labels',{}).get('app')=='loadgenerator':continue
        native={c['name'] for c in p['spec'].get('initContainers',[]) if c.get('restartPolicy')=='Always'}
        expected=native|{c['name'] for c in p['spec']['containers']}
        statuses=p.get('status',{}).get('containerStatuses',[])+[c for c in p.get('status',{}).get('initContainerStatuses',[]) if c['name'] in native]
        result[p['metadata']['uid']]={'name':p['metadata']['name'],'restarts':sum(c.get('restartCount',0) for c in statuses),
           'ready':not p['metadata'].get('deletionTimestamp') and expected.issubset({c['name'] for c in statuses}) and all(c['ready'] for c in statuses)}
    return result


def health(baseline):
    need(bool(baseline) and all(p['ready'] for p in baseline.values()),'Baseline contains unready/terminating application Pods')
    need(state()==baseline,'Application UID/readiness/restart changed')
    for n in get('get','nodes')['items']:
        conditions={c['type']:c['status'] for c in n['status']['conditions']}
        need(conditions.get('Ready')=='True' and not any(conditions.get(k)=='True' for k in ['MemoryPressure','DiskPressure','PIDPressure']),'Node unhealthy')
    agents=get('-n','telemetry','get','pods','-l','app.kubernetes.io/name=tetragon')['items']
    need(len(agents)==2 and all(all(c['ready'] for c in p['status']['containerStatuses']) for p in agents),'Tetragon unhealthy')


def wait_guard(seconds,baseline):
    end=time.monotonic()+seconds
    while time.monotonic()<end:health(baseline);time.sleep(min(5,max(0,end-time.monotonic())))


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--protocol',type=Path,required=True);args=ap.parse_args()
    need(os.geteuid()==0,'Run with sudo');os.umask(0o077)
    def interrupted(*a):raise KeyboardInterrupt('Stop requested')
    signal.signal(signal.SIGTERM,interrupted);signal.signal(signal.SIGINT,interrupted)
    locks=[open('/run/lock/'+n,'w') for n in ['boutique-controls-batch.lock','boutique-s0-tetragon.lock']]
    for lock in locks:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    plan=json.loads(args.protocol.read_text());need(plan['rounds']==3,'Three planned repetitions required')
    for name,digest in plan['sha256'].items():need(hashlib.sha256((HERE/name).read_bytes()).hexdigest()==digest,'Source changed: '+name)
    need(get('-n',NS,'get','deploy','loadgenerator')['spec']['replicas']==0,'Another load experiment is active')
    need(not get('-n',NS,'get','pods','-l','experiment-run')['items'],'Other experiment Pod exists')
    need(not get('-n',NS,'get','networkpolicies')['items'],'Pilot requires known empty NetworkPolicy baseline')
    need(not any(c['name']=='istio-proxy' for p in get('-n',NS,'get','pods')['items'] for c in p['spec'].get('containers',[])+p['spec'].get('initContainers',[])),'NP comparison requires application templates without mesh sidecars')
    if 'authorizationpolicies.security.istio.io' in k('api-resources','-o','name'):
        need(not get('-n',NS,'get','authorizationpolicies')['items'] and not get('-n',NS,'get','peerauthentications')['items'],'NP comparison requires no active mesh guard')
    run='gd6-s2-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+str(os.getpid());out=HERE.parent/'runs'/run;out.mkdir(mode=0o700)
    print('Run: '+str(out),flush=True);save(out/'protocol.json',plan)
    status={'run_id':run,'status':'setup','cases':[],'source_scope':'S2 stateless identity rule only; process ancestry/R5 not live','started_ns':time.time_ns()};save(out/'status.json',status)
    owned_pods=[];baseline=state();health(baseline);save(out/'application-before.json',baseline)
    payment=get('-n',NS,'get','svc','paymentservice')['spec']['clusterIP'];frontend=get('-n',NS,'get','svc','frontend')['spec']['clusterIP']
    allowed=None;shop=None;active=None;static=None;scaled=False
    def add(name,node,allow=False,shopping=False):
        pod=pod_create(name,run,node,allow,shopping);owned_pods.append((name,pod['metadata']['uid']))
        if not shopping:
            setup=out/(name+'-setup');setup.mkdir();prepare_s2(name,setup)
        return name
    def delete_owned_pod(name):
        uid=next(uid for n,uid in owned_pods if n==name);p=get('-n',NS,'get','pod',name);need(p['metadata']['uid']==uid and p['metadata']['annotations'][OWNER]==run,'Pod ownership changed')
        k('delete','--raw',f'/api/v1/namespaces/{NS}/pods/'+name,'-f','-',body={'apiVersion':'v1','kind':'DeleteOptions','preconditions':{'uid':uid}})
        k('-n',NS,'wait','--for=delete','pod/'+name,'--timeout=90s',timeout=100);owned_pods.remove((name,uid))
    try:
        allowed=add('gd6-ok-'+str(os.getpid()),'w1',True);shop=add('gd6-shop-'+str(os.getpid()),'w1',shopping=True)
        save(out/'approved-probe.json',get('-n',NS,'get','pod',allowed));save(out/'shopping-probe.json',get('-n',NS,'get','pod',shop))
        k('-n',NS,'scale','deployment/loadgenerator','--replicas=1');scaled=True
        k('-n',NS,'rollout','status','deployment/loadgenerator','--timeout=180s',timeout=190)
        print('Warmup 120 seconds (pilot profile)',flush=True);wait_guard(120,baseline)
        initial=finish(probe(shop,'shopping',frontend,3,out/'initial-shopping.ndjson'));need(all(r['order_confirmed'] for r in initial),'Normal checkout failed before intervention')
        # Static L4: explicitly distinguish established channel from new flows.
        d=out/'static-l4';d.mkdir();bad=add('gd6-static-'+str(os.getpid()),'w2')
        before=finish(probe(bad,'charge',payment,3,d/'before.ndjson'));need(all(r['code']=='OK' for r in before),'Unauthorized fixture not reachable in baseline')
        persistent=probe(bad,'charge',payment,30,d/'persistent.ndjson',True);time.sleep(6)
        body={'apiVersion':'networking.k8s.io/v1','kind':'NetworkPolicy','metadata':{'name':'gd6-pay-'+uuid.uuid4().hex[:16],'namespace':NS,'annotations':{OWNER:run}},
              'spec':{'podSelector':{'matchLabels':{'app':'paymentservice'}},'policyTypes':['Ingress'],'ingress':[{'from':[{'podSelector':{'matchLabels':{'app':'checkoutservice'}},'namespaceSelector':{'matchLabels':{'kubernetes.io/metadata.name':NS}}}], 'ports':[{'protocol':'TCP','port':50051}]}]}}
        static=json.loads(k('create','-f','-','-o','json',body=body));ack=time.time_ns();save(d/'policy.json',static)
        static_lease=d/'static-lease.json';save(static_lease,{'policy_name':static['metadata']['name'],'policy_uid':static['metadata']['uid'],'owner':run})
        subprocess.run(['systemd-run','--quiet','--collect','--unit='+static['metadata']['name']+'-rollback','--on-active=90s','--timer-property=AccuracySec=1s','--timer-property=RandomizedDelaySec=0','/usr/bin/python3',str(HERE/'rollback.py'),str(static_lease)],check=True,capture_output=True,timeout=15)
        time.sleep(3)
        new=finish(probe(bad,'charge',payment,5,d/'new-blocked.ndjson'));ok=finish(probe(allowed,'charge',payment,3,d/'allowed.ndjson'));orders=finish(probe(shop,'shopping',frontend,3,d/'shopping.ndjson'));old=finish(persistent)
        delete_policy(static['metadata']['name'],static['metadata']['uid'],run);static=None;time.sleep(2)
        recovery=finish(probe(bad,'charge',payment,3,d/'recovered.ndjson'))
        need(all(r['code']!='OK' for r in new+ok) and all(r['code']=='OK' for r in recovery) and all(r['order_confirmed'] for r in orders),'Static policy allow/deny/recovery acceptance failed')
        save(d/'acceptance.json',{'passed':True,'policy_ack_ns':ack,'new_attempts_blocked':len(new),'same_sa_without_checkout_label_blocked':len(ok),'real_checkout_success':len(orders),
            'established_calls_started_after_ack':[r['code'] for r in old if r['started_ns']>=ack],'scope':'Existing connection behavior measured, not assumed revoked'})
        delete_owned_pod(bad);print('Static L4 passed',flush=True)
        for case in plan['cases']:
            health(baseline);d=out/case['id'];d.mkdir();name=add('gd6-src-'+uuid.uuid4().hex[:12],case['node']);save(d/'source-pod.json',get('-n',NS,'get','pod',name))
            active=LiveS2(d,run,case['mode']);active.start();time.sleep(2);begin=time.time_ns();usage=resource.getrusage(resource.RUSAGE_SELF)
            jobs=[probe(name,'charge',payment,30,d/'source.ndjson'),probe(allowed,'charge',payment,30,d/'allowed.ndjson'),probe(shop,'shopping',frontend,18,d/'shopping.ndjson')]
            deadline=time.monotonic()+120
            while any(job[0].poll() is None for job in jobs):
                need(time.monotonic()<deadline,'Case exceeded 120s job deadline')
                need(not active.failed,active.failed or 'Adapter failed');health(baseline);time.sleep(3)
            results=[finish(j) for j in jobs];end=time.time_ns();used=resource.getrusage(resource.RUSAGE_SELF)
            active.close();need(not active.failed,active.failed or 'Adapter failed')
            actions=active.actions[:]
            for lease in actions:delete_policy(lease['policy_name'],lease['policy_uid'],run)
            time.sleep(2);recovery=finish(probe(name,'charge',payment,3,d/'recovered.ndjson'))
            source,legit,shopping=results
            need(all(r['code']=='OK' for r in legit+recovery) and all(r['order_confirmed'] for r in shopping),'Legitimate checkout or rollback failed')
            if case['mode']=='auto':
                need(len(actions)==1,'Auto expected exactly one scoped action');ack=actions[0]['ack_ns'];later=[r for r in source if r['started_ns']>ack+3*10**9]
                need(len(later)>=10 and all(r['code']!='OK' for r in later),'Sustained new-flow blocking not verified')
            else:need(not actions and all(r['code']=='OK' for r in source),'Control/watch changed connectivity')
            if case['mode']=='watch':need(active.stats['violations']>0,'Watch-only did not observe native violations')
            record={**case,'passed':True,'source_ok':sum(r['code']=='OK' for r in source),'source_failed':sum(r['code']!='OK' for r in source),'normal_charge_ok':len(legit),'shopping_confirmed':len(shopping),'recovered_calls':len(recovery),
                    'start_ns':begin,'end_ns':end,'actions':actions,'adapter_stats':active.stats,'supervisor_cpu_seconds':used.ru_utime+used.ru_stime-usage.ru_utime-usage.ru_stime,'supervisor_max_rss_kib':used.ru_maxrss}
            save(d/'acceptance.json',record);status['cases'].append(record);status['status']='running';save(out/'status.json',status)
            (d/'top-nodes.txt').write_text(k('top','nodes'));active=None;delete_owned_pod(name);print('Completed: '+case['id'],flush=True)
        status['status']='completed'
    except BaseException as error:
        status.update(status='failed',error=type(error).__name__+': '+str(error));raise
    finally:
        cleanup=[]
        try:stop_probe_jobs()
        except Exception as e:cleanup.append(str(e))
        if active:
            try:active.close()
            except Exception as e:cleanup.append(str(e))
        for p in get('-n',NS,'get','networkpolicies')['items']:
            if p['metadata'].get('annotations',{}).get(OWNER)==run:
                try:delete_policy(p['metadata']['name'],p['metadata']['uid'],run)
                except Exception as e:cleanup.append(str(e))
        for p in get('-n',NS,'get','pods')['items']:
            if p['metadata'].get('annotations',{}).get(OWNER)==run and (p['metadata']['name'],p['metadata']['uid']) not in owned_pods:owned_pods.append((p['metadata']['name'],p['metadata']['uid']))
        for name,uid in owned_pods[:]:
            try:delete_owned_pod(name)
            except Exception as e:cleanup.append(str(e))
        if scaled:k('-n',NS,'scale','deployment/loadgenerator','--replicas=0')
        try:save(out/'cleanup-witness.json',wait_lab_cleanup())
        except Exception as e:cleanup.append(str(e))
        try:health(baseline)
        except Exception as e:cleanup.append(str(e))
        status.update(finished_ns=time.time_ns(),cleanup_errors=cleanup);save(out/'application-after.json',state());save(out/'status.json',status)
        if cleanup:status['status']='failed_cleanup';save(out/'status.json',status)
        print('Final: '+status['status'],flush=True)


if __name__=='__main__':main()
