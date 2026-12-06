"""Launch a pilot with independent API/context witnesses for later auditing.

This wrapper is not detector input. It leaves all failures and raw evidence.
"""
import argparse,hashlib,json,os,shutil,subprocess,sys,time
from pathlib import Path
from gd6_common import HERE,NS,need,k,get,save


def main():
    ap=argparse.ArgumentParser();ap.add_argument('kind',choices=['np','mesh']);a=ap.parse_args();need(os.geteuid()==0,'sudo required');os.umask(0o077)
    script,protocol=('run_s2.py','s2-pilot-protocol-v3.json') if a.kind=='np' else ('run_mesh.py','mesh-pilot-protocol-v3.json')
    context={'observed_ns':time.time_ns(),'payment':get('-n',NS,'get','svc','paymentservice'),'slices':get('-n',NS,'get','endpointslices','-l','kubernetes.io/service-name=paymentservice')}
    p=subprocess.Popen([sys.executable,str(HERE/script),'--protocol',str(HERE/protocol)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,bufsize=1);out=None;witness=None;fh=None;eh=None
    try:
        for line in p.stdout:
            print(line,end='',flush=True)
            if line.startswith('Run: ') and out is None:
                out=Path(line[5:].strip()).resolve();need(out.parent==HERE.parent/'runs','Unexpected run path')
                save(out/'observer-service-context.json',context)
                if a.kind=='np':
                    fh=open(out/'policy-watch.jsonstream','w');eh=open(out/'policy-watch.stderr','w')
                    witness=subprocess.Popen(['k3s','kubectl','-n',NS,'get','networkpolicies','--watch','--output-watch-events','-o','json'],stdout=fh,stderr=eh)
            if witness:need(witness.poll() is None,'API policy witness exited before pilot completed')
        rc=p.wait();need(rc==0,'Pilot process failed; retain the run and inspect status')
    finally:
        if p.poll() is None:p.terminate();p.wait(timeout=180)
        if witness:witness.terminate();witness.wait(timeout=15);fh.close();eh.close()
        if out:
            for _ in range(20):
                if not get('-n',NS,'get','pods','-l','experiment-run')['items'] and not get('-n',NS,'get','pods','-l','app=loadgenerator')['items']:break
                time.sleep(2)
            final={'observed_ns':time.time_ns(),'networkpolicies':get('-n',NS,'get','networkpolicies'),'pods':get('-n',NS,'get','pods'),'loadgenerator':get('-n',NS,'get','deploy','loadgenerator'),'nodes':get('get','nodes'),'agents':get('-n','telemetry','get','pods','-l','app.kubernetes.io/name=tetragon'),'payment_service':get('-n',NS,'get','svc','paymentservice')}
            if a.kind=='mesh':final.update(authorizationpolicies=get('-n',NS,'get','authorizationpolicies'),peerauthentications=get('-n',NS,'get','peerauthentications'))
            save(out/'observer-final-context.json',final)
            plan=json.loads((out/'protocol.json').read_text());src=out/'source';src.mkdir(exist_ok=True)
            for name,digest in plan['sha256'].items():
                data=(HERE/name).read_bytes();need(hashlib.sha256(data).hexdigest()==digest,'Source changed during run: '+name)
                target=src/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)

if __name__=='__main__':main()
