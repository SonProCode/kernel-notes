"""Roll back only this pilot's persistent payment guard and mesh templates.

Leaves Istio control plane/CRDs installed. Never broad-deletes mesh resources.
"""
import argparse,fcntl,json,os,time
from pathlib import Path
from gd6_common import HERE,NS,need,get,save
from mesh_policy import delete
from setup_mesh import restore

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--run',type=Path,required=True);ap.add_argument('--setup-snapshot',type=Path,required=True);ap.add_argument('--check-only',action='store_true');a=ap.parse_args()
    need(os.geteuid()==0,'sudo required');locks=[open('/run/lock/'+n,'w') for n in ['boutique-controls-batch.lock','boutique-s0-tetragon.lock']]
    for lock in locks:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    need(get('-n',NS,'get','deploy','loadgenerator')['spec']['replicas']==0,'Stop load experiment first')
    need(not get('-n',NS,'get','pods','-l','experiment-run')['items'],'Experiment Pod exists')
    run=json.loads((a.run/'status.json').read_text());need(run['status']=='completed','Use only completed pilot deployment records')
    setup=json.loads(a.setup_snapshot.read_text());need(setup['status']=='completed','Use successful setup snapshot')
    out=HERE.parent/'runs'/('gd6-rollback-'+str(time.time_ns()));out.mkdir(mode=0o700)
    # Validate ALL templates/UIDs before removing any guard.
    for name,entry in setup['deployments'].items():
        dep=get('-n',NS,'get','deploy',name);need(dep['metadata']['uid']==entry['uid'] and dep['spec']['template']==entry['installed_template'],'Deployment changed; inspect before rollback')
    auth=run['deployed_authorization'];strict=json.loads((a.run/'peer-authentication.json').read_text())
    targets=[('authorizationpolicy','authorizationpolicies',auth['name'],auth['uid']),('peerauthentication','peerauthentications',strict['metadata']['name'],strict['metadata']['uid'])]
    current=[]
    for kind,plural,name,uid in targets:
        p=get('-n',NS,'get',kind,name);need(p['metadata']['uid']==uid and p['metadata']['annotations']['lab.kernel-notes.io/owner']==run['run_id'],'Guard ownership changed');current.append(p)
    save(out/'policies-before.json',current)
    if a.check_only:
        save(out/'result.json',{'check_only':True,'can_rollback':True,'source_run':run['run_id'],'setup_run':setup['run_id'],'checked_ns':time.time_ns()})
        print('Rollback preconditions passed; no cluster changes: '+str(out));raise SystemExit(0)
    for kind,plural,name,uid in targets:delete(kind,plural,name,uid,run['run_id'])
    restore(setup);save(out/'result.json',{'completed':True,'source_run':run['run_id'],'setup_run':setup['run_id'],'restored_ns':time.time_ns(),'istio_control_plane_retained':True})
    print('Rollback evidence: '+str(out))
