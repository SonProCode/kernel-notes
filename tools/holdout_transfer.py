"""Bounded observation/export of ONE authorized lab batch; password on stdin.

Never starts/retries an experiment. Does not fit, score, commit or publish.
SSH host key is pinned to the already verified launch record.
"""
import argparse,hashlib,json,re,shutil,sys,time
from datetime import datetime,timezone
from pathlib import Path
import paramiko
from publish_repeats import sudo,export_script

ROOT=Path(__file__).resolve().parents[1]
LAB=ROOT/'Testbed_Online_Boutique'
FOLDER=LAB/'detection/holdout-20261203'


def save(path,value):
    temp=path.with_suffix(path.suffix+'.tmp')
    temp.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8');temp.replace(path)


def sha(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1024**2),b''):h.update(block)
    return h.hexdigest()


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--wait',action='store_true');ap.add_argument('--export',action='store_true')
    args=ap.parse_args();password=sys.stdin.readline().rstrip('\r\n')
    if not password:raise ValueError('Password required on stdin')
    launch=json.loads((FOLDER/'launch.json').read_text());batch=launch['batch']
    if not re.fullmatch(r'/home/sonth32/Testbed_Online_Boutique/runs/batch-repeats-20261203T\d{6}Z-\d+',batch):raise ValueError('Unexpected batch')
    class Pin(paramiko.MissingHostKeyPolicy):
        def missing_host_key(self,client,host,key):
            if sha_key(key)!=launch['ssh_host_key_sha256']:raise paramiko.SSHException('Host key changed')
    def connect():
        ssh=paramiko.SSHClient();ssh.set_missing_host_key_policy(Pin())
        ssh.connect(launch['host'],username='sonth32',password=password,allow_agent=False,look_for_keys=False,timeout=10)
        return ssh
    deadline=time.monotonic()+9*3600
    while True:
        if time.monotonic()>deadline:raise TimeoutError('Finite observation deadline exceeded')
        try:
            with connect() as ssh:
                state=json.loads(sudo(ssh,password,'cat '+batch+'/batch.json'))
                active=next((c for c in state['cases'] if c['case_id']==state.get('current_case')),None)
                status={'observed_at_windows_utc':datetime.now(timezone.utc).isoformat(),'batch':Path(batch).name,
                        'status':state['status'],'completed':sum(c['status']=='completed' for c in state['cases']),
                        'planned':len(state['cases']),'current_case':state.get('current_case'),'heartbeat_vm_utc':state.get('heartbeat'),
                        'case_elapsed_seconds':state.get('case_elapsed_seconds'),'error':state.get('error'),
                        'terminal':state['status'] not in ['preflight','running','reviewing']}
                save(FOLDER/'status.json',status);print(json.dumps(status),flush=True)
                if status['terminal']:break
                if not args.wait:return
        except (paramiko.SSHException,OSError,TimeoutError) as error:
            print('Transient observation error: '+type(error).__name__,flush=True)
            if not args.wait:raise
        time.sleep(45)
    if not args.export:return
    incoming=LAB/'data-prep/_delivery/holdout-20261203-export'
    incoming.mkdir(exist_ok=False)
    with connect() as ssh:
        remote=sudo(ssh,password,'python3 -',export_script(batch)).strip()
        if not re.fullmatch(r'/tmp/repeats-export-[a-z0-9_]+',remote):raise ValueError('Unexpected staging path')
        with ssh.open_sftp() as sftp:
            def download(source,target):
                target.mkdir(exist_ok=False)
                for item in sftp.listdir_attr(source):
                    if item.filename in ['.','..'] or '/' in item.filename or '\\' in item.filename:raise ValueError('Unsafe name')
                    dest=target/item.filename;src=source+'/'+item.filename
                    if item.st_mode & 0o170000 == 0o040000:download(src,dest)
                    elif item.st_mode & 0o170000 == 0o100000:
                        sftp.get(src,str(dest));h=hashlib.sha256()
                        with sftp.open(src,'rb') as f:
                            for block in iter(lambda:f.read(1024**2),b''):h.update(block)
                        if sha(dest)!=h.hexdigest():raise ValueError('Download mismatch')
                    else:raise ValueError('Refuse nonregular export member')
            download(remote,incoming/'payload')
    exported=incoming/'payload/runs';local_batch=json.loads((exported/Path(batch).name/'batch.json').read_text())
    for case in local_batch['cases']:
        if case.get('archive'):
            if sha(exported/case['run_id']/'dataset.tar.gz')!=case['archive']:raise ValueError('Archive differs from case record')
    for source in exported.iterdir():
        if (LAB/'runs'/source.name).exists():raise FileExistsError('Never overwrite existing run '+source.name)
    for source in exported.iterdir():shutil.copytree(source,LAB/'runs'/source.name)
    save(FOLDER/'transfer.json',{'passed':True,'batch':Path(batch).name,'terminal_status':local_batch['status'],
                               'local_runs_root':str(LAB/'runs'),'remote_temporary_export':remote,
                               'all_downloads_sha256_verified':True,'case_archive_hashes_verified':True,
                               'exported_at_windows_utc':datetime.now(timezone.utc).isoformat()})
    print('Export verified: '+local_batch['status'],flush=True)
    if local_batch['status']!='completed':raise SystemExit('Acquisition failed; exported evidence retained; no scoring allowed')


def sha_key(key):return hashlib.sha256(key.asbytes()).hexdigest()


if __name__=='__main__':main()
