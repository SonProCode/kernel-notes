"""Run the bounded live S2 responder without creating any test actor.

Default watch-only. Auto is limited to one eligible opt-in lab source per run.
Normal exit rolls back; an independent timer bounds policy lifetime on a crash.
"""
import argparse,fcntl,os,signal,time,uuid
from gd6_common import HERE,need,save,get,delete_policy
from live_s2 import LiveS2

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--mode',choices=['watch','auto'],default='watch');p.add_argument('--seconds',type=int,default=300);a=p.parse_args()
    need(os.geteuid()==0,'sudo required');need(30<=a.seconds<=900,'Duration must be 30..900s')
    locks=[open('/run/lock/'+n,'w') for n in ['boutique-controls-batch.lock','boutique-s0-tetragon.lock']]
    for lock in locks:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    stop=False
    def interrupted(*args):
        global stop;stop=True
    signal.signal(signal.SIGTERM,interrupted);signal.signal(signal.SIGINT,interrupted)
    owner='gd6-live-'+uuid.uuid4().hex;out=HERE.parent/'runs'/owner;out.mkdir(mode=0o700);live=LiveS2(out,owner,a.mode)
    print('Run: '+str(out),flush=True)
    try:
        live.start();deadline=time.monotonic()+a.seconds
        while not stop and time.monotonic()<deadline:
            need(not live.failed,live.failed or 'Adapter failed');time.sleep(.5)
    finally:
        live.close()
        for obj in get('-n','boutique','get','networkpolicies')['items']:
            if obj['metadata'].get('annotations',{}).get('lab.kernel-notes.io/owner')==owner:delete_policy(obj['metadata']['name'],obj['metadata']['uid'],owner)
        save(out/'controller-result.json',{'mode':a.mode,'error':live.failed,'actions':live.actions,'stats':live.stats,'scope':'One eligible source per bounded invocation; not all v2.1 rules or all workloads'})
