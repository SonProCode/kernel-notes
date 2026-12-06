"""Collect a completed GD6 run, preserving raw bytes and checking transfer SHA256.

Password comes from GD6_SSH_PASSWORD or an interactive prompt, never a file.
"""
import argparse,getpass,hashlib,json,os,shlex,tarfile,time
from pathlib import Path
import paramiko


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--run',required=True);ap.add_argument('--witness');ap.add_argument('--unit');ap.add_argument('--destination',type=Path,required=True);a=ap.parse_args()
    if not a.run.startswith('gd6-') or '/' in a.run:raise ValueError('Expected one GD6 run basename')
    password=os.environ.get('GD6_SSH_PASSWORD') or getpass.getpass('SSH password: ')
    s=paramiko.SSHClient();s.load_host_keys(str(Path.home()/'.ssh/known_hosts'));s.set_missing_host_key_policy(paramiko.RejectPolicy())
    s.connect('192.168.141.142',username='sonth32',password=password,allow_agent=False,look_for_keys=False,timeout=10)
    def root(script):
        i,o,e=s.exec_command("sudo -S -p '' python3 -",timeout=180);i.write(password+'\n'+script);i.flush();i.channel.shutdown_write()
        out=o.read().decode();err=e.read().decode();rc=o.channel.recv_exit_status()
        if rc:raise RuntimeError(err+out)
        return json.loads(out)
    last=None;deadline=time.monotonic()+2700
    while True:
        state=root("import json,pathlib\np=pathlib.Path('/home/sonth32/Testbed_Online_Boutique/runs')/"+repr(a.run)+"\ns=json.loads((p/'status.json').read_text());print(json.dumps({'status':s['status'],'completed':len(s.get('cases',[])),'error':s.get('error')}))")
        if state!=last:print(json.dumps(state),flush=True);last=state
        if state['status'] not in ['running','setup']:break
        if time.monotonic()>deadline:raise TimeoutError('Monitor limit reached; experiment remains under its own supervisor')
        time.sleep(30)
    if a.unit:
        deadline=time.monotonic()+240
        while True:
            unit=root("import json,subprocess\ns=subprocess.check_output(['systemctl','show',"+repr(a.unit)+",'-p','ActiveState','--value'],text=True).strip();print(json.dumps({'state':s}))")
            if unit['state'] in ['inactive','failed']:break
            if time.monotonic()>deadline:raise TimeoutError('Pilot wrapper has not finished cleanup/witness snapshots')
            time.sleep(3)
    script='''import json,pathlib,subprocess,time,hashlib,tarfile,os,shutil
base=pathlib.Path('/home/sonth32/Testbed_Online_Boutique');p=base/'runs'/RUN
if WITNESS:subprocess.run(['systemctl','stop',WITNESS],check=True)
def get(*args):return json.loads(subprocess.check_output(['k3s','kubectl',*args,'-o','json']))
for _ in range(15):
 if not get('-n','boutique','get','pods','-l','app=loadgenerator')['items']:break
 time.sleep(2)
final={'observed_ns':time.time_ns(),'networkpolicies':get('-n','boutique','get','networkpolicies'),'pods':get('-n','boutique','get','pods'),'loadgenerator':get('-n','boutique','get','deployment','loadgenerator'),'nodes':get('get','nodes'),'agents':get('-n','telemetry','get','pods','-l','app.kubernetes.io/name=tetragon'),'payment_service':get('-n','boutique','get','service','paymentservice')}
final_path=p/('export-final-context.json' if (p/'observer-final-context.json').exists() else 'observer-final-context.json')
if final_path.exists():raise ValueError('Refuse overwrite an existing final snapshot')
final_path.write_text(json.dumps(final,indent=2)+'\\n')
plan=json.loads((p/'protocol.json').read_text());source=p/'source';source.mkdir(exist_ok=True)
for name,digest in plan['sha256'].items():
 target=source/name
 data=(target if target.exists() else base/'mitigation'/name).read_bytes()
 if hashlib.sha256(data).hexdigest()!=digest:raise ValueError('Source changed before export: '+name)
 target=source/name;target.parent.mkdir(parents=True,exist_ok=True)
 if target.exists() and target.read_bytes()!=data:raise ValueError('Source snapshot differs')
 target.write_bytes(data)
archive=pathlib.Path('/tmp')/(RUN+'-evidence.tar.gz')
if archive.exists():raise ValueError('Refuse overwrite existing evidence archive')
with tarfile.open(archive,'w:gz') as t:t.add(p,arcname=p.name)
os.chown(archive,1000,1000);os.chmod(archive,0o600)
print(json.dumps({'archive':str(archive),'bytes':archive.stat().st_size,'sha256':hashlib.sha256(archive.read_bytes()).hexdigest(),'run':RUN}))
'''.replace('RUN',repr(a.run)).replace('WITNESS',repr(a.witness))
    info=root(script);a.destination.mkdir(parents=True,exist_ok=False);archive=a.destination/'evidence.tar.gz'
    with s.open_sftp() as ftp:ftp.get(info['archive'],str(archive))
    if hashlib.sha256(archive.read_bytes()).hexdigest()!=info['sha256']:raise ValueError('Transfer checksum differs')
    with tarfile.open(archive) as t:
        for m in t.getmembers():
            target=(a.destination/m.name).resolve()
            if not target.is_relative_to(a.destination.resolve()) or not (m.isfile() or m.isdir()):raise ValueError('Unsafe archive member')
        t.extractall(a.destination)
    (a.destination/'transfer.json').write_text(json.dumps(info,indent=2)+'\n');print(json.dumps(info),flush=True);s.close()

if __name__=='__main__':main()
