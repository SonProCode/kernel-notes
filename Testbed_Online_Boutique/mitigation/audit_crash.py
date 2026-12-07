"""Independent evidence checks for the SIGKILL/TTL smoke test."""
import argparse,hashlib,json
from pathlib import Path

def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def need(v,m):
    if not v:raise ValueError(m)

def audit(p):
    a=read(p/'acceptance.json');lease=a['lease'];expired=a['expiry'];policy=read(p/'policy-before-kill.json');source=read(p/'source-pod.json')
    need(a['passed'] and a['returncode']==-9,'Creating process was not killed with SIGKILL')
    need(a['killed_ns']<lease['expires_ns'] and a['child_pid']>1,'Process was not killed before lease expiry')
    need(lease['subject_uid']==source['metadata']['uid']==a['source_uid'],'Wrong source UID')
    need(source['metadata']['namespace']=='boutique' and source['metadata']['annotations']['lab.kernel-notes.io/allow-quarantine']=='true','Fixture scope differs')
    need(lease['policy_uid']==policy['metadata']['uid']==expired['policy_uid'],'Policy/reaper UID differs')
    need(expired['expired_at_ns']>a['killed_ns'],'Policy expired before creating process was killed')
    seconds=(expired['expired_at_ns']-lease['ack_ns'])/1e9;need(5<=seconds<25,'Unexpected independent expiry time')
    need(policy['spec']['podSelector']=={'matchLabels':{'lab.kernel-notes.io/subject':source['metadata']['labels']['lab.kernel-notes.io/subject']}},'Wrong isolation selector')
    need(policy['metadata']['annotations']['lab.kernel-notes.io/owner']==lease['owner']==p.name,'Wrong policy owner')
    need(set(policy['spec']['policyTypes'])=={'Ingress','Egress'} and not policy['spec'].get('ingress') and not policy['spec'].get('egress'),'Crash fixture was not actually isolated in both directions')
    need(read(p/'cleanup-witness.json')['passed'],'Crash fixture cleanup did not pass')
    return {'passed':True,'run_id':p.name,'creating_process_killed_before_expiry':True,'returncode':a['returncode'],'policy_uid':lease['policy_uid'],'independent_expiry_seconds':seconds,'graceful_cleanup_verified':True,'scope':'5s lease on idle opt-in Pod, actual quarantine implementation; not a SIGKILL of every component in the controller stack','auditor_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('run',type=Path);ap.add_argument('--report',type=Path,required=True);a=ap.parse_args();r=audit(a.run);a.report.write_bytes((json.dumps(r,indent=2)+'\n').encode());print(json.dumps(r))
