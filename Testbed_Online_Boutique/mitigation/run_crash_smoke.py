"""Real SIGKILL test: independent quarantine reaper outlives its creating process.

Only an idle, standalone opt-in lab Pod is isolated. Lease shortened to 5s;
the same quarantine implementation and timer properties are used in pilots.
"""
import argparse,fcntl,json,os,subprocess,sys,time,uuid
from pathlib import Path
from gd6_common import HERE,NS,OWNER,need,k,get,save,quarantine,delete_policy,wait_lab_cleanup


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--lease-child');ap.add_argument('--owner');ap.add_argument('--output',type=Path);a=ap.parse_args()
    if a.lease_child:
        pod=get('-n',NS,'get','pod',a.lease_child);need(pod['metadata']['annotations'][OWNER]==a.owner and a.lease_child.startswith('gd6-crash-'),'Wrong crash fixture')
        lease=quarantine(pod,a.owner,a.output,ttl=5);print(json.dumps({'pid':os.getpid(),'lease':lease}),flush=True);time.sleep(600);return
    need(os.geteuid()==0,'sudo required');os.umask(0o077)
    locks=[open('/run/lock/'+n,'w') for n in ['boutique-controls-batch.lock','boutique-s0-tetragon.lock']]
    for lock in locks:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    need(get('-n',NS,'get','deploy','loadgenerator')['spec']['replicas']==0 and not get('-n',NS,'get','pods','-l','experiment-run')['items'],'Other experiment active')
    need(not get('-n',NS,'get','netpol')['items'],'Unknown policy baseline')
    from run_s2 import pod_create,state,health
    baseline=state();health(baseline);run='gd6-crash-'+str(time.time_ns());out=HERE.parent/'runs'/run;out.mkdir(mode=0o700)
    src=None;child=None;lease=None
    try:
        src=pod_create('gd6-crash-'+uuid.uuid4().hex[:10],run,'w2');save(out/'source-pod.json',src)
        child=subprocess.Popen([sys.executable,str(HERE/'run_crash_smoke.py'),'--lease-child',src['metadata']['name'],'--owner',run,'--output',str(out)],stdout=subprocess.PIPE,stderr=open(out/'child.stderr','w'),text=True)
        # communicate is deliberately not used: the child remains alive until killed.
        import selectors
        selector=selectors.DefaultSelector();selector.register(child.stdout,selectors.EVENT_READ)
        need(selector.select(timeout=20),'Lease child did not produce evidence');message=json.loads(child.stdout.readline());selector.close();lease=message['lease']
        need(child.pid==message['pid'] and child.poll() is None and time.time_ns()<lease['expires_ns'],'Child/lease was not alive before SIGKILL')
        policy=get('-n',NS,'get','netpol',lease['policy_name']);save(out/'policy-before-kill.json',policy);killed=time.time_ns();child.kill();child.wait(timeout=10);need(child.returncode==-9,'Child was not killed with SIGKILL')
        deadline=time.monotonic()+25
        while any(p['metadata']['uid']==lease['policy_uid'] for p in get('-n',NS,'get','netpol')['items']):
            need(time.monotonic()<deadline,'Independent reaper did not remove crashed-child quarantine');time.sleep(1)
        expired=out/(lease['policy_name']+'-lease-expired.json');need(expired.exists(),'Independent reaper receipt missing')
        save(out/'acceptance.json',{'passed':True,'source_uid':src['metadata']['uid'],'child_pid':child.pid,'returncode':child.returncode,'killed_ns':killed,'lease':lease,'expiry':json.loads(expired.read_text())})
    finally:
        if child and child.poll() is None:child.kill();child.wait(timeout=10)
        if lease and any(p['metadata']['uid']==lease['policy_uid'] for p in get('-n',NS,'get','netpol')['items']):delete_policy(lease['policy_name'],lease['policy_uid'],run)
        for p in get('-n',NS,'get','pods')['items']:
            if p['metadata'].get('annotations',{}).get(OWNER)==run:k('delete','--raw',f'/api/v1/namespaces/{NS}/pods/'+p['metadata']['name'],'-f','-',body={'apiVersion':'v1','kind':'DeleteOptions','preconditions':{'uid':p['metadata']['uid']}})
        save(out/'cleanup-witness.json',wait_lab_cleanup());health(baseline)
    print('Crash smoke: '+str(out),flush=True)

if __name__=='__main__':main()
