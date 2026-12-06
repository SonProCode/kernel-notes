"""Publish already-audited GD6 evidence assets; no credentials stored or printed."""
import argparse,hashlib,json,subprocess
from pathlib import Path
from urllib.parse import urlparse
import publish_gd5 as github

ROOT=Path(__file__).resolve().parents[1];LAB=ROOT/'Testbed_Online_Boutique';M=LAB/'mitigation';TAG='gd6-s2-pilot-v1-20261206'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--asset',type=Path,action='append',required=True);a=ap.parse_args()
    for name in ['results-np-v2.json','results-mesh-v3.json','results-guards.json']:
        if not read(M/name)['passed']:raise ValueError('Required audit has not passed: '+name)
    for name,h in read(LAB/'detection/holdout-20261203/frozen.json')['files_sha256'].items():
        if sha(LAB/name)!=h:raise ValueError('GD5 baseline changed: '+name)
    if len({p.name for p in a.asset})!=len(a.asset):raise ValueError('Asset basenames must be unique')
    files=[{'path':str(p.resolve()),'name':p.name,'sha256':sha(p),'bytes':p.stat().st_size} for p in a.asset]
    s=github.session();commit=subprocess.check_output(['git','-C',str(ROOT),'rev-parse','HEAD'],text=True).strip();github.api(s,'GET','/commits/'+commit)
    body='GĐ6 pilot S2: NetworkPolicy collector/watch/auto × 3; mTLS + AuthorizationPolicy × 3; guards/TTL/rollback. Giữ cả lượt NP v1 lỗi. Có raw telemetry, policy witnesses, client receipts và source/protocol. Đây là pilot, chưa phải benchmark cuối GĐ7.\n\nGD6_EVIDENCE_VERSION=1'
    response=s.get(f'https://api.github.com/repos/{github.REPOSITORY}/releases/tags/{TAG}',timeout=30)
    if response.status_code==404:release=github.api(s,'POST','/releases',json={'tag_name':TAG,'target_commitish':commit,'name':'GĐ6: S2 tự động cô lập và phân quyền API','body':body,'draft':True})
    else:
        response.raise_for_status();release=response.json()
        if 'GD6_EVIDENCE_VERSION=1' not in release.get('body',''):raise ValueError('Existing release is unrelated')
    assets=github.api(s,'GET',f'/releases/{release["id"]}/assets')
    for item,path in zip(files,a.asset):
        old=next((x for x in assets if x['name']==item['name']),None)
        if old:
            if old.get('digest')!='sha256:'+item['sha256'] or old['size']!=item['bytes']:raise ValueError('Existing release asset differs')
            continue
        url=release['upload_url'].split('{',1)[0]
        if urlparse(url).netloc!='uploads.github.com' or urlparse(url).scheme!='https':raise ValueError('Unexpected upload host')
        with path.open('rb') as stream:r=s.post(url,params={'name':path.name},data=stream,headers={'Content-Type':'application/octet-stream','Content-Length':str(item['bytes'])},timeout=(20,300))
        r.raise_for_status();asset=r.json()
        if asset.get('digest')!='sha256:'+item['sha256'] or asset['size']!=item['bytes']:raise ValueError('GitHub checksum differs')
    release=github.api(s,'PATCH',f'/releases/{release["id"]}',json={'draft':False});assets=github.api(s,'GET',f'/releases/{release["id"]}/assets')
    meta={'status':'published','tag':TAG,'release_url':release['html_url'],'source_commit':commit,'assets':[{k:x[k] for k in ['name','size','digest','browser_download_url']} for x in assets]}
    (M/'release.json').write_bytes((json.dumps(meta,indent=2)+'\n').encode());print(json.dumps(meta))

if __name__=='__main__':main()
