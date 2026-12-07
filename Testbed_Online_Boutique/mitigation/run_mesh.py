"""Three bounded L7 canaries: real mTLS identities and an established gRPC channel.

Policy application is scheduled here, NOT claimed to be detector-triggered.
The separately tested NP controller supplies the automatic-response branch.
"""
import argparse,fcntl,hashlib,json,os,signal,subprocess,time,uuid
from pathlib import Path
from gd6_common import HERE,NS,OWNER,SUBJECT,OPTIN,need,k,get,save,wait_lab_cleanup
from run_s2 import IMAGE,probe,finish,state,health,stop_probe_jobs
from s2_support import prepare_s2
from live_s2 import LiveS2
from mesh_policy import authorization,delete


def create_probe(run,out,allowed=False,shopping=False,mesh=True):
    name='gd6-mesh-'+uuid.uuid4().hex[:12]
    labels={'app':'gd6-shopping' if shopping else 'gd6-approved-probe' if allowed else 'gd6-probe','experiment-run':run,SUBJECT:uuid.uuid4().hex}
    if mesh:labels['sidecar.istio.io/inject']='true'
    else:labels['sidecar.istio.io/inject']='false'
    body={'apiVersion':'v1','kind':'Pod','metadata':{'name':name,'namespace':NS,'labels':labels,'annotations':{OWNER:run,OPTIN:'false'}},
          'spec':{'automountServiceAccountToken':False,'serviceAccountName':'checkoutservice' if allowed else 'default','restartPolicy':'Never','activeDeadlineSeconds':1800,
          'nodeSelector':{'lab.slot':'w2' if not allowed and not shopping else 'w1'},'securityContext':{'runAsUser':10000,'runAsGroup':10000,'fsGroup':10000},'volumes':[{'name':'tmp','emptyDir':{}}],
          'containers':[{'name':'actor','image':IMAGE,'imagePullPolicy':'IfNotPresent','command':['python3','-c','import time;time.sleep(1700)'],
            'volumeMounts':[{'name':'tmp','mountPath':'/tmp'}],'securityContext':{'allowPrivilegeEscalation':False,'readOnlyRootFilesystem':True,'capabilities':{'drop':['ALL']}},
            'resources':{'requests':{'cpu':'20m','memory':'32Mi'},'limits':{'cpu':'500m','memory':'256Mi'}}}]}}
    k('create','-f','-',body=body);k('-n',NS,'wait','--for=condition=Ready','pod/'+name,'--timeout=180s',timeout=190)
    pod=get('-n',NS,'get','pod',name);save(out/(name+'.json'),pod)
    r=subprocess.run(['k3s','kubectl','-n',NS,'exec','-i',name,'-c','actor','--','python3','-c',"import sys;from pathlib import Path;Path('/tmp/gd6-client.py').write_bytes(sys.stdin.buffer.read())"],input=(HERE/'probe_client.py').read_bytes(),capture_output=True,timeout=20);r.check_returncode()
    if not shopping:
        setup=out/(name+'-setup');setup.mkdir();prepare_s2(name,setup)
    return pod


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--protocol',type=Path,required=True);a=ap.parse_args()
    need(os.geteuid()==0,'sudo required');os.umask(0o077)
    def interrupted(*args):raise KeyboardInterrupt('Stop requested')
    signal.signal(signal.SIGTERM,interrupted);signal.signal(signal.SIGINT,interrupted)
    locks=[open('/run/lock/'+n,'w') for n in ['boutique-controls-batch.lock','boutique-s0-tetragon.lock']]
    for lock in locks:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    need(get('-n',NS,'get','deploy','loadgenerator')['spec']['replicas']==0,'Other load experiment active')
    need(not get('-n',NS,'get','pods','-l','experiment-run')['items'],'Other experiment Pod exists')
    need(not get('-n',NS,'get','authorizationpolicies')['items'] and not get('-n',NS,'get','peerauthentications')['items'],'Unknown mesh policy baseline')
    plan=json.loads(a.protocol.read_text())
    for name,digest in plan['sha256'].items():need(hashlib.sha256((HERE/name).read_bytes()).hexdigest()==digest,'Source changed: '+name)
    run='gd6-mesh-'+str(time.time_ns());out=HERE.parent/'runs'/run;out.mkdir(mode=0o700);save(out/'protocol.json',plan)
    status={'run_id':run,'status':'setup','cases':[],'started_ns':time.time_ns()};save(out/'status.json',status);print('Run: '+str(out),flush=True)
    baseline=state();health(baseline);save(out/'application-before.json',baseline);adapter=None;lease=None;strict=None;success=False
    def remove_lease():
        nonlocal lease
        if lease:delete(lease['kind'],lease['plural'],lease['name'],lease['uid'],run);lease=None
    try:
        bad=create_probe(run,out);good=create_probe(run,out,allowed=True);shop=create_probe(run,out,shopping=True,mesh=False)
        badname=bad['metadata']['name'];goodname=good['metadata']['name'];shopname=shop['metadata']['name']
        save(out/'source-pod.json',bad);save(out/'approved-probe.json',good)
        payment=get('-n',NS,'get','svc','paymentservice')['spec']['clusterIP'];frontend=get('-n',NS,'get','svc','frontend')['spec']['clusterIP']
        pre=finish(probe(shopname,'shopping',frontend,3,out/'pre-strict-shopping.ndjson'));need(all(r['order_confirmed'] for r in pre),'Checkout failed before STRICT')
        strict=json.loads(k('create','-f','-','-o','json',body={'apiVersion':'security.istio.io/v1','kind':'PeerAuthentication','metadata':{'name':'gd6-payment-strict','namespace':NS,'annotations':{OWNER:run}},'spec':{'selector':{'matchLabels':{'app':'paymentservice'}},'mtls':{'mode':'STRICT'}}}));save(out/'peer-authentication.json',strict);time.sleep(3)
        unmeshed=create_probe(run,out,mesh=False);plain=finish(probe(unmeshed['metadata']['name'],'charge',payment,3,out/'plaintext-rejected.ndjson'))
        need(all(r['code']!='OK' for r in plain),'STRICT unexpectedly accepted plaintext')
        # Plain caller fails authentication; meshed wrong caller must still work
        # before ALLOW policy, proving later failure is authorization, not TLS.
        k('-n',NS,'scale','deployment/loadgenerator','--replicas=1');k('-n',NS,'rollout','status','deployment/loadgenerator','--timeout=180s',timeout=190)
        time.sleep(30) # mesh canary warm-up; not a formal performance cohort
        for round_no in range(1,4):
            health(baseline);d=out/('r'+str(round_no));d.mkdir();adapter=LiveS2(d,run,'watch');adapter.start();time.sleep(2)
            before=finish(probe(badname,'charge',payment,3,d/'before.ndjson',True));need(all(r['code']=='OK' for r in before),'Wrong-SA mTLS caller not allowed in authorization-off control')
            # Each caller can retain a different upstream HTTP/2 connection.
            # Source recovery does not prove the approved caller has dropped its
            # old method-filtering listener. Observe that caller's convergence too.
            deadline=time.monotonic()+30;method_transition=[];streak=0;method_begin=time.time_ns()
            while streak<3:
                need(time.monotonic()<deadline,'Approved caller unlisted-method baseline did not converge within 30 seconds')
                trial=finish(probe(goodname,'unlisted_method',payment,1,d/('unlisted-baseline-transition-'+str(len(method_transition))+'.ndjson')))[0]
                method_transition.append(trial);streak=streak+1 if trial['code']=='UNIMPLEMENTED' else 0
            need(time.monotonic()<=deadline,'Approved caller method baseline completed outside convergence bound')
            save(d/'unlisted-baseline-convergence.json',{'observation_started_ns':method_begin,'stable_ns':time.time_ns(),'receipts':method_transition,'expected_code':'UNIMPLEMENTED','required_consecutive_results':3,'deadline_seconds':30})
            unlisted=finish(probe(goodname,'unlisted_method',payment,3,d/'unlisted-before.ndjson'));need(all(r['code']=='UNIMPLEMENTED' for r in unlisted),'Unlisted method baseline did not reach the gRPC server')
            start_ns=time.time_ns();jobs=[probe(badname,'charge',payment,30,d/'source-persistent.ndjson',True),probe(goodname,'charge',payment,30,d/'approved-persistent.ndjson',True)]
            time.sleep(6);lease=authorization(run,d,ttl=120);time.sleep(3)
            orders=finish(probe(shopname,'shopping',frontend,5,d/'shopping.ndjson'))
            unlisted=finish(probe(goodname,'unlisted_method',payment,3,d/'unlisted-denied.ndjson'));need(all(r['code']=='PERMISSION_DENIED' for r in unlisted),'Allowed SA was incorrectly authorized for an unlisted RPC path')
            source,approved=[finish(j) for j in jobs];time.sleep(2);adapter.close();need(not adapter.failed,'Live watcher failed: '+str(adapter.failed));adapter=None
            ack=lease['ack_ns'];later=[r for r in source if r['started_ns']>ack+3*10**9]
            need(any(r['code']=='OK' and r['time_ns']<ack for r in source),'No success before authorization activation on same channel')
            need(len(later)>=10 and all(r['code']=='PERMISSION_DENIED' for r in later),'Persistent RPC authorization denial not established')
            need(all(r['code']=='OK' for r in approved) and all(r['order_confirmed'] for r in orders),'Approved identity or real checkout failed')
            pod=get('-n',NS,'get','pods','-l','app=paymentservice')['items'];pod=next(p for p in pod if not p['metadata'].get('deletionTimestamp'))
            (d/'payment-proxy.log').write_text(k('-n',NS,'logs',pod['metadata']['name'],'-c','istio-proxy','--since=3m'))
            save(d/'payment-pod.json',pod);save(d/'policy-observed.json',get('-n',NS,'get','authorizationpolicy',lease['name']))
            remove_lease();removed_ns=time.time_ns();deadline=time.monotonic()+30;transition=[];streak=0
            while streak<3:
                need(time.monotonic()<deadline,'Authorization rollback did not converge within 30 seconds')
                trial=finish(probe(badname,'charge',payment,1,d/('recovery-transition-'+str(len(transition))+'.ndjson'),True))[0]
                transition.append(trial);streak=streak+1 if trial['code']=='OK' else 0
            need(time.monotonic()<=deadline,'Authorization rollback completed after 30-second convergence limit')
            save(d/'recovery-convergence.json',{'delete_ack_ns':removed_ns,'stable_ns':time.time_ns(),'receipts':transition,'required_consecutive_successes':3,'deadline_seconds':30})
            recovered=finish(probe(badname,'charge',payment,3,d/'recovered.ndjson',True));need(all(r['code']=='OK' for r in recovered),'Authorization rollback did not remain stable')
            record={'round':round_no,'passed':True,'source_success':sum(r['code']=='OK' for r in source),'source_permission_denied':sum(r['code']=='PERMISSION_DENIED' for r in source),'approved_success':len(approved),'real_checkout_success':len(orders),'rollback_success':len(recovered),'start_ns':start_ns,'policy_ack_ns':ack}
            save(d/'acceptance.json',record);status['cases'].append(record);status['status']='running';save(out/'status.json',status);(d/'top-nodes.txt').write_text(k('top','nodes'));print('Passed mesh round '+str(round_no),flush=True)
        # Leave a clearly owned, durable payment guard after the pilot.
        final=out/'deployed';final.mkdir();lease=authorization(run,final,ttl=0);time.sleep(3)
        deadline=time.monotonic()+30;activation=[];streak=0
        while streak<3:
            need(time.monotonic()<deadline,'Final authorization did not become observably active within 30 seconds')
            trial=finish(probe(badname,'charge',payment,1,final/('activation-'+str(len(activation))+'.ndjson'),True))[0]
            activation.append(trial);streak=streak+1 if trial['code']=='PERMISSION_DENIED' else 0
        need(time.monotonic()<=deadline,'Final authorization activation exceeded 30 seconds')
        save(final/'activation-convergence.json',{'policy_ack_ns':lease['ack_ns'],'observation_started_ns':activation[0]['started_ns'],'stable_ns':time.time_ns(),'receipts':activation,'required_consecutive_denials':3,'deadline_seconds':30})
        finalorders=finish(probe(shopname,'shopping',frontend,5,final/'shopping.ndjson'));need(all(r['order_confirmed'] for r in finalorders),'Final protected checkout failed')
        need(all(r['code']=='PERMISSION_DENIED' for r in finish(probe(badname,'charge',payment,3,final/'source-denied.ndjson',True))),'Final guard not active')
        health(baseline);success=True;status['status']='completed';status['deployed_authorization']=lease;lease=None
    except BaseException as e:
        status.update(status='failed',error=type(e).__name__+': '+str(e));raise
    finally:
        errors=[]
        try:stop_probe_jobs()
        except Exception as e:errors.append(str(e))
        if adapter:
            try:adapter.close()
            except Exception as e:errors.append(str(e))
        try:remove_lease()
        except Exception as e:errors.append(str(e))
        if strict and not success:
            try:delete('peerauthentication','peerauthentications',strict['metadata']['name'],strict['metadata']['uid'],run)
            except Exception as e:errors.append(str(e))
        for pod in get('-n',NS,'get','pods')['items']:
            if pod['metadata'].get('annotations',{}).get(OWNER)==run:
                try:k('delete','--raw',f'/api/v1/namespaces/{NS}/pods/'+pod['metadata']['name'],'-f','-',body={'apiVersion':'v1','kind':'DeleteOptions','preconditions':{'uid':pod['metadata']['uid']}})
                except Exception as e:errors.append(str(e))
        k('-n',NS,'scale','deployment/loadgenerator','--replicas=0')
        try:save(out/'cleanup-witness.json',wait_lab_cleanup());health(baseline)
        except Exception as e:errors.append(str(e))
        save(out/'application-after.json',state());status.update(cleanup_errors=errors,finished_ns=time.time_ns())
        if errors:status['status']='failed_cleanup'
        save(out/'status.json',status);print('Final: '+status['status'],flush=True)

if __name__=='__main__':main()
