"""Finish ONE already-started holdout job, then optionally publish its evidence.

Bounded to nine hours. Never starts, retries, or changes a lab experiment.
Uses the existing Git credential helper in memory for authorized publication.
"""
import argparse,hashlib,json,os,subprocess,sys,time,zipfile
from datetime import datetime,timezone
from pathlib import Path
from urllib.parse import urlparse
import requests
import publish_gd5 as github
from report_holdout import render

ROOT=Path(__file__).resolve().parents[1];LAB=ROOT/'Testbed_Online_Boutique'
F=LAB/'detection/holdout-20261203';DATA=LAB/'derived/gd5-holdout-20261203'
TAG='gd5-holdout-v1-20261203';NAME='gd5-holdout-20261203-evidence.zip'
DEADLINE=time.monotonic()+9*3600


def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024**2),b''):h.update(b)
    return h.hexdigest()
def save(p,value):
    temp=p.with_suffix(p.suffix+'.tmp');temp.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8');temp.replace(p)
def git(*args):return subprocess.check_output(['git','-C',str(ROOT),*args],text=True).rstrip('\r\n')


def stage(name):
    save(F/'pipeline-status.json',{'stage':name,'status':'running','at_windows_utc':datetime.now(timezone.utc).isoformat()})
    print('Pipeline: '+name,flush=True)


def code_check():
    for name,digest in read(F/'analysis-code-freeze.json')['files_sha256'].items():
        if sha(ROOT/name)!=digest:raise ValueError('Analysis implementation changed: '+name)


def run(name,*args):
    stage(name)
    with (F/(name+'.log')).open('w',encoding='utf-8') as log:
        p=subprocess.run([sys.executable,*args],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,env={**os.environ,'PYTHONIOENCODING':'utf-8'},timeout=max(1,DEADLINE-time.monotonic()))
    if p.returncode:raise RuntimeError(name+' failed; inspect '+name+'.log; artifacts retained')


def package():
    delivery=LAB/'data-prep/_delivery';target=delivery/NAME
    if target.exists():raise FileExistsError('Never overwrite evidence package')
    launch=read(F/'launch.json');batch=LAB/'runs'/Path(launch['batch']).name;state=read(batch/'batch.json')
    roots=[DATA,F,batch,*[LAB/'runs'/c['run_id'] for c in state['cases']],LAB/'experiments/repeat-protocol-v3.json']
    roots += [ROOT/name for name in read(F/'analysis-code-freeze.json')['files_sha256']]
    files=sorted({p for root in roots for p in ([root] if root.is_file() else root.rglob('*')) if p.is_file()})
    index={}
    for p in files:
        if p.is_symlink() or not p.resolve().is_relative_to(ROOT):raise ValueError('Escaped package source')
        index[p.relative_to(ROOT).as_posix()]=sha(p)
    with zipfile.ZipFile(target,'x') as z:
        for p in files:
            name=p.relative_to(ROOT).as_posix()
            z.write(p,name,compress_type=zipfile.ZIP_STORED if p.suffix in ['.gz','.parquet'] else zipfile.ZIP_DEFLATED,compresslevel=3)
        z.writestr('EVIDENCE-SHA256.json',json.dumps(index,indent=2)+'\n')
    with zipfile.ZipFile(target) as z:
        for name,digest in index.items():
            h=hashlib.sha256()
            with z.open(name) as stream:
                for b in iter(lambda:stream.read(1024**2),b''):h.update(b)
            if h.hexdigest()!=digest:raise ValueError('Packaged member differs: '+name)
    digest=sha(target);(delivery/(NAME+'.sha256')).write_text(digest+'  '+NAME+'\n',encoding='utf-8')
    save(F/'release.json',{'status':'packaged','tag':TAG,'name':NAME,'sha256':digest,'size':target.stat().st_size,
                          'members_verified':len(index),'all_24_raw_archives_included':True,'canonical_labels_parquet_included':True})
    return target


def commit_results(message):
    launch=read(F/'launch.json');batch=LAB/'runs'/Path(launch['batch']).name;state=read(batch/'batch.json')
    owned=['.gitignore','build.py','index.html','30-detector-v21-hau-kiem.html','31-kiem-chung-du-lieu-moi.html',
           'Testbed_Online_Boutique/SHA256SUMS.txt','Testbed_Online_Boutique/detection/holdout-20261203',
           'Testbed_Online_Boutique/detection/holdout_pipeline.py','Testbed_Online_Boutique/detection/holdout_data_audit.py',
           'Testbed_Online_Boutique/detection/holdout_result_audit.py','Testbed_Online_Boutique/detection/test_holdout_pipeline.py',
           'tools/holdout_transfer.py','tools/finish_holdout.py','tools/report_holdout.py',batch.relative_to(ROOT).as_posix()]
    owned += ['Testbed_Online_Boutique/runs/'+c['run_id'] for c in state['cases'] if c.get('run_id')]
    dirty=git('status','--porcelain').splitlines()
    for line in dirty:
        name=line[3:]
        if not any(name==p or name.startswith(p.rstrip('/')+'/') for p in owned):raise ValueError('Unrelated working-tree change; publication paused: '+name)
    checksum=LAB/'SHA256SUMS.txt';entries={}
    for line in checksum.read_text(encoding='utf-8').splitlines():
        digest,name=line.split('  ',1);entries[name]=digest
    files=git('ls-files','--cached','--others','--exclude-standard','--','Testbed_Online_Boutique').splitlines()
    for name in files:
        p=ROOT/name
        if p!=checksum and p.is_file() and any(name==q or name.startswith(q.rstrip('/')+'/') for q in owned):entries[p.relative_to(LAB).as_posix()]=sha(p)
    checksum.write_text(''.join(d+'  '+n+'\n' for n,d in sorted(entries.items())),encoding='utf-8')
    subprocess.run(['git','add','--',*owned],cwd=ROOT,check=True,stdout=subprocess.DEVNULL)
    # Raw experiment metadata intentionally preserves terminal padding/blank
    # lines (kubectl top and Locust). Never rewrite evidence to satisfy style.
    style_paths=[p for p in owned if p.endswith(('.py','.html')) or p in ['.gitignore','.gitattributes']]
    style_paths += ['Testbed_Online_Boutique/detection/holdout-20261203/README.md','Testbed_Online_Boutique/detection/holdout-20261203/RESULTS.md']
    r=subprocess.run(['git','-c','core.whitespace=blank-at-eol,blank-at-eof,space-before-tab,cr-at-eol','diff','--cached','--check','--',*style_paths],cwd=ROOT,capture_output=True,text=True)
    if r.returncode:raise ValueError('Whitespace check failed: '+r.stdout[:500])
    subprocess.run(['git','commit','-q','-m',message],cwd=ROOT,check=True)
    subprocess.run(['git','push','origin','main'],cwd=ROOT,check=True)
    return git('rev-parse','HEAD')


def publish(target,commit):
    meta=read(F/'release.json');s=github.session();marker='HOLDOUT_SHA256='+meta['sha256']
    response=s.get(f'https://api.github.com/repos/{github.REPOSITORY}/releases/tags/{TAG}',timeout=30)
    if response.status_code==404:
        release=github.api(s,'POST','/releases',json={'tag_name':TAG,'target_commitish':commit,'name':'GĐ5: kiểm chứng v2.1 trên 24 case thu mới',
            'draft':True,'prerelease':False,'body':'Raw archives, canonical events, separate labels, Parquet, frozen-baseline outputs and audits. Same known scenario families; no retuning.\n\n'+marker})
    else:
        response.raise_for_status();release=response.json()
        if marker not in release.get('body',''):raise ValueError('Existing release differs; refuse overwrite')
    for path in [target,target.with_name(target.name+'.sha256')]:
        existing=github.api(s,'GET',f'/releases/{release["id"]}/assets');old=next((a for a in existing if a['name']==path.name),None)
        digest='sha256:'+sha(path)
        if old:
            if old.get('digest')!=digest or old['size']!=path.stat().st_size:raise ValueError('Existing asset differs')
            continue
        upload=release['upload_url'].split('{',1)[0]
        if urlparse(upload).netloc!='uploads.github.com' or urlparse(upload).scheme!='https':raise ValueError('Unexpected upload URL')
        with path.open('rb') as stream:r=s.post(upload,params={'name':path.name},data=stream,headers={'Content-Type':'application/octet-stream','Content-Length':str(path.stat().st_size)},timeout=(20,900))
        if not r.ok:raise RuntimeError('Asset upload HTTP '+str(r.status_code))
        asset=r.json()
        if asset.get('digest')!=digest or asset['size']!=path.stat().st_size:raise ValueError('GitHub asset checksum differs')
    release=github.api(s,'PATCH',f'/releases/{release["id"]}',json={'draft':False})
    assets=github.api(s,'GET',f'/releases/{release["id"]}/assets')
    meta.update(status='published',release_url=release['html_url'],source_commit=commit,assets=[{k:a[k] for k in ['name','size','digest','browser_download_url']} for a in assets])
    save(F/'release.json',meta)


def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--publish',action='store_true');args=ap.parse_args()
    stage('waiting_for_verified_transfer');deadline=DEADLINE
    while not (F/'transfer.json').exists():
        if time.monotonic()>deadline:raise TimeoutError('Finite job deadline exceeded')
        time.sleep(45)
    transfer=read(F/'transfer.json')
    if not transfer['passed'] or transfer['terminal_status']!='completed':raise RuntimeError('Acquisition failed; preserve evidence and do not score')
    code_check();batch=LAB/'runs'/transfer['batch']
    run('prepare','Testbed_Online_Boutique/detection/holdout_pipeline.py','prepare','--batch',str(batch))
    run('data-audit','Testbed_Online_Boutique/detection/holdout_data_audit.py')
    run('evaluate','Testbed_Online_Boutique/detection/holdout_pipeline.py','evaluate')
    run('result-audit','Testbed_Online_Boutique/detection/holdout_result_audit.py');code_check()
    stage('packaging');render();target=package();render()
    subprocess.run([sys.executable,'build.py'],cwd=ROOT,check=True)
    if args.publish:
        commit=commit_results('Publish frozen v2.1 evaluation and audits on the new temporal cohort')
        stage('publishing_release');publish(target,commit);render();subprocess.run([sys.executable,'build.py'],cwd=ROOT,check=True)
        save(F/'pipeline-status.json',{'stage':'published','status':'complete','completed_at_windows_utc':datetime.now(timezone.utc).isoformat()})
        commit=commit_results('Link the verified new-cohort evidence release from the learning website')
        expected=(ROOT/'31-kiem-chung-du-lieu-moi.html').read_bytes().replace(b'\r\n',b'\n')
        for attempt in range(30):
            try:
                response=requests.get('https://sonprocode.github.io/kernel-notes/31-kiem-chung-du-lieu-moi.html',params={'revision':commit,'attempt':attempt},timeout=20)
                if response.ok and response.content.replace(b'\r\n',b'\n')==expected:
                    print('Published and public Pages content verified: '+commit,flush=True);return
            except requests.RequestException:pass
            time.sleep(15)
        raise RuntimeError('GitHub release and commits published; Pages content verification still pending')
    save(F/'pipeline-status.json',{'stage':'locally_complete','status':'complete'})


if __name__=='__main__':
    try:main()
    except BaseException as error:
        save(F/'pipeline-status.json',{'status':'failed','error':type(error).__name__+': '+str(error),'at_windows_utc':datetime.now(timezone.utc).isoformat()})
        render();raise
