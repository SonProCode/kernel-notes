"""Install a pinned minimal mesh, injecting ONLY checkoutservice/paymentservice.

No namespace-wide injection. On failure restore our exact Deployment templates.
Istio CRDs/control plane remain installed for inspection, never broad-purged.
"""
import argparse,copy,fcntl,hashlib,json,os,signal,subprocess,time
from gd6_common import HERE,NS,OWNER,need,k,get,save,wait_application_stable


def restore(snapshot):
    for name,entry in reversed(list(snapshot['deployments'].items())):
        if 'installed_template' not in entry:continue
        dep=get('-n',NS,'get','deploy',name)
        need(dep['metadata']['uid']==entry['uid'],'Deployment UID changed; inspect before rollback')
        need(dep['spec']['template']==entry['installed_template'],'Deployment template changed outside this setup; inspect before rollback')
        k('-n',NS,'patch','deployment',name,'--type=json','-p',json.dumps([
            {'op':'test','path':'/metadata/uid','value':entry['uid']},
            {'op':'test','path':'/spec/template','value':entry['installed_template']},
            {'op':'replace','path':'/spec/template','value':entry['original_template']}]))
        k('-n',NS,'rollout','status','deployment/'+name,'--timeout=180s',timeout=190)
    wait_application_stable()


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--istioctl');ap.add_argument('--rollback',type=__import__('pathlib').Path);ap.add_argument('--resume',type=__import__('pathlib').Path);ap.add_argument('--reuse-control-plane',type=__import__('pathlib').Path);a=ap.parse_args()
    need(os.geteuid()==0,'sudo required');os.umask(0o077)
    def interrupted(*args):raise KeyboardInterrupt('Stop requested')
    signal.signal(signal.SIGTERM,interrupted);signal.signal(signal.SIGINT,interrupted)
    locks=[open('/run/lock/'+n,'w') for n in ['boutique-controls-batch.lock','boutique-s0-tetragon.lock']]
    for lock in locks:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    need(get('-n',NS,'get','deploy','loadgenerator')['spec']['replicas']==0,'Stop other load experiments first')
    if a.rollback:
        snap=json.loads(a.rollback.read_text());restore(snap);print('Restored pre-mesh Deployment templates. Remove only owned mesh policies separately.');return
    need(a.istioctl,'Provide the SHA-verified 1.32.1 istioctl binary')
    need(hashlib.sha256(__import__('pathlib').Path(a.istioctl).read_bytes()).hexdigest()=='174aa1945b0a1ce8512c0cba81205e26602991522a5290b06b531ca801f63f8f','Unexpected istioctl binary SHA256')
    need(not get('-n',NS,'get','pods','-l','experiment-run')['items'],'Other experiment Pod exists')
    need(not get('-n',NS,'get','netpol')['items'],'Unexpected NetworkPolicy baseline')
    existing='authorizationpolicies.security.istio.io' in k('api-resources','-o','name')
    if existing:
        need(bool(a.resume) != bool(a.reuse_control_plane),'Provide either failed --resume or successful --reuse-control-plane snapshot')
        previous=json.loads((a.resume or a.reuse_control_plane).read_text());need(previous['status']==('failed' if a.resume else 'completed') and previous['istio_version']=='1.32.1','Snapshot status/version differs from requested recovery mode')
        for name,entry in previous['deployments'].items():
            dep=get('-n',NS,'get','deploy',name);need(dep['metadata']['uid']==entry['uid'] and dep['spec']['template']==entry['original_template'],'Failed setup rollback is incomplete or template changed')
        pilot=get('-n','istio-system','get','deploy','istiod');need(all(c['image'].endswith(':1.32.1') for c in pilot['spec']['template']['spec']['containers']),'Unexpected existing mesh version')
        need(not get('-n',NS,'get','authorizationpolicies')['items'] and not get('-n',NS,'get','peerauthentications')['items'],'Unknown mesh policies exist')
    out=HERE.parent/'runs'/('gd6-mesh-setup-'+str(time.time_ns()));out.mkdir(mode=0o700)
    snapshot={'run_id':out.name,'deployments':{},'started_ns':time.time_ns(),'status':'setup','istio_version':'1.32.1','istioctl_sha256':hashlib.sha256(__import__('pathlib').Path(a.istioctl).read_bytes()).hexdigest()}
    for name in ['paymentservice','checkoutservice']:
        dep=get('-n',NS,'get','deploy',name);snapshot['deployments'][name]={'uid':dep['metadata']['uid'],'original_template':dep['spec']['template']}
    save(out/'snapshot.json',snapshot);env={**os.environ,'KUBECONFIG':'/etc/rancher/k3s/k3s.yaml'}
    try:
        for action,args in [('manifest',['manifest','generate','-f',str(HERE/'manifests/istio-minimal.yaml')]),('install',['install','-y','-f',str(HERE/'manifests/istio-minimal.yaml')])]:
            p=subprocess.run([a.istioctl,*args],capture_output=True,text=True,timeout=480,env=env)
            (out/(action+'.stdout')).write_text(p.stdout);(out/(action+'.stderr')).write_text(p.stderr);p.check_returncode()
        k('-n','istio-system','rollout','status','deployment/istiod','--timeout=180s',timeout=190)
        for name,entry in snapshot['deployments'].items():
            template=copy.deepcopy(entry['original_template']);template['metadata'].setdefault('labels',{})['sidecar.istio.io/inject']='true';template['metadata'].setdefault('annotations',{})[OWNER]=out.name
            k('-n',NS,'patch','deployment',name,'--type=json','-p',json.dumps([
                {'op':'test','path':'/metadata/uid','value':entry['uid']},
                {'op':'test','path':'/spec/template','value':entry['original_template']},
                {'op':'replace','path':'/spec/template','value':template}]))
            entry['installed_template']=get('-n',NS,'get','deploy',name)['spec']['template'];save(out/'snapshot.json',snapshot)
            k('-n',NS,'rollout','status','deployment/'+name,'--timeout=240s',timeout=250)
            pods=get('-n',NS,'get','pods','-l','app='+name)['items']
            need(any(any(c['name']=='istio-proxy' and c['ready'] for c in p['status'].get('containerStatuses',[])+p['status'].get('initContainerStatuses',[])) for p in pods if not p['metadata'].get('deletionTimestamp')),'Sidecar not ready: '+name)
        save(out/'rollout-settled.json',{'pods':wait_application_stable(),'observed_ns':time.time_ns()})
        snapshot.update(status='completed',finished_ns=time.time_ns());save(out/'snapshot.json',snapshot)
        save(out/'nodes.json',get('get','nodes'));save(out/'pods.json',get('-n',NS,'get','pods'))
        (out/'top-nodes.txt').write_text(k('top','nodes'));print('Mesh setup completed: '+str(out),flush=True)
    except BaseException as e:
        snapshot.update(status='failed',error=type(e).__name__+': '+str(e));save(out/'snapshot.json',snapshot)
        restore(snapshot);raise

if __name__=='__main__':main()
