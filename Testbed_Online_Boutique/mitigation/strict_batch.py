"""Finite GD6 recheck sequencer. Existing NP -> guards -> SIGKILL -> mesh setup -> mesh.

Each phase retains its own locks, evidence and acceptance. This sequencer never
changes detector thresholds or retries failed cohorts. Independent auditors run
on the collected artifacts afterwards.
"""
import argparse,fcntl,json,os,signal,subprocess,sys,time
from pathlib import Path
from gd6_common import HERE,need,save,get,NS


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--np-run',required=True);ap.add_argument('--np-unit',required=True);ap.add_argument('--setup-snapshot',type=Path,required=True);a=ap.parse_args()
    need(os.geteuid()==0,'sudo required');os.umask(0o077);lock=open('/run/lock/boutique-gd6-strict-batch.lock','w');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    need(a.np_run.startswith('gd6-s2-') and '/' not in a.np_run,'Expected one NP run basename')
    out=HERE.parent/'runs'/('gd6-strict-batch-'+str(time.time_ns()));out.mkdir(mode=0o700)
    st={'status':'waiting_np','np_run':a.np_run,'phases':[],'started_ns':time.time_ns()};save(out/'batch.json',st);print('Batch: '+str(out),flush=True);child=None
    def interrupted(*args):raise KeyboardInterrupt('Strict batch stopped')
    signal.signal(signal.SIGTERM,interrupted);signal.signal(signal.SIGINT,interrupted)
    def run_phase(name,argv,limit):
        nonlocal child
        st['status']=name;save(out/'batch.json',st);started=time.time_ns()
        with (out/(name+'.log')).open('w') as log:
            child=subprocess.Popen([sys.executable,*argv],cwd=HERE.parent,stdout=log,stderr=subprocess.STDOUT,text=True)
            try:code=child.wait(timeout=limit)
            except BaseException:
                child.terminate()
                try:child.wait(timeout=180)
                except subprocess.TimeoutExpired:child.kill();child.wait(timeout=10)
                raise
        need(code==0,name+' failed; evidence retained in '+str(out/(name+'.log')))
        text=(out/(name+'.log')).read_text();prefix={'guards':'Guard run: ','crash':'Crash smoke: ','setup':'Mesh setup completed: ','mesh':'Run: '}[name]
        matches=[line[len(prefix):] for line in text.splitlines() if line.startswith(prefix)];need(len(matches)==1,'Cannot identify '+name+' evidence directory')
        phase=Path(matches[0]);need(phase.parent==HERE.parent/'runs','Unexpected evidence path')
        record={'phase':name,'run':phase.name,'started_ns':started,'finished_ns':time.time_ns(),'exit_code':code};st['phases'].append(record);save(out/'batch.json',st);print(json.dumps(record),flush=True);child=None
        return phase
    try:
        deadline=time.monotonic()+2700
        while True:
            unit=subprocess.check_output(['systemctl','show',a.np_unit,'-p','ActiveState','--value'],text=True).strip()
            if unit in ['inactive','failed']:break
            need(time.monotonic()<deadline,'NP supervision deadline exceeded');time.sleep(10)
        npdir=HERE.parent/'runs'/a.np_run;np=json.loads((npdir/'status.json').read_text())
        need(np['status']=='completed' and len(np['cases'])==9 and not np['cleanup_errors'],'NP cohort did not pass; do not advance')
        need(json.loads((npdir/'wrapper-cleanup-witness.json').read_text())['passed'],'NP wrapper did not settle')
        guards=run_phase('guards',[str(HERE/'run_guard_smoke.py')],600);need(json.loads((guards/'acceptance.json').read_text())['passed'],'Guard tests failed')
        crash=run_phase('crash',[str(HERE/'run_crash_smoke.py')],300);need(json.loads((crash/'acceptance.json').read_text())['passed'],'SIGKILL reaper test failed')
        setup=run_phase('setup',[str(HERE/'setup_mesh.py'),'--istioctl',str(HERE/'bin/istioctl-1.32.1'),'--reuse-control-plane',str(a.setup_snapshot)],1200);need(json.loads((setup/'snapshot.json').read_text())['status']=='completed','Mesh setup failed')
        mesh=run_phase('mesh',[str(HERE/'launch_pilot.py'),'mesh'],1800);result=json.loads((mesh/'status.json').read_text())
        need(result['status']=='completed' and len(result['cases'])==3 and not result['cleanup_errors'],'Mesh cohort failed')
        need(not get('-n',NS,'get','pods','-l','experiment-run')['items'],'Temporary Pod remains')
        st.update(status='completed',finished_ns=time.time_ns());save(out/'batch.json',st);print('Strict batch completed',flush=True)
    except BaseException as error:
        st.update(status='failed',error=type(error).__name__+': '+str(error),finished_ns=time.time_ns());save(out/'batch.json',st);raise
    finally:
        if child and child.poll() is None:
            child.terminate()
            try:child.wait(timeout=180)
            except subprocess.TimeoutExpired:child.kill();child.wait(timeout=10)

if __name__=='__main__':main()
