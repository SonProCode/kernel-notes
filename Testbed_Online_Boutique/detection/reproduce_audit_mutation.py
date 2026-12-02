"""Deliberately corrupt a NEW disposable copy; never alter released results.

Shows why count/incident consistency alone cannot certify alert reasons.
Requires the full local canonical dataset and Kubernetes snapshots.
"""
import argparse
from datetime import datetime,timezone
import gzip,json,shutil,subprocess,sys
from pathlib import Path
from semantic_release_gate import HERE,LAB,DATA,sha,read,verify_sums,verify_case

RID='s2-20261128T073020Z-3334713'


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--copy',type=Path,default=LAB/'data-prep/_delivery/semantic-mutation-check')
    ap.add_argument('--report',type=Path,default=HERE/'review/20261202/mutation-check.json')
    args=ap.parse_args();source=HERE/'results/v2.1';target=args.copy.resolve()
    if target.exists():raise ValueError('Use a new disposable copy path')
    if not target.is_relative_to((LAB/'data-prep/_delivery').resolve()):
        raise ValueError('Disposable copy must stay under data-prep/_delivery')
    original={p.relative_to(source).as_posix():sha(p) for p in source.rglob('*') if p.is_file()}
    shutil.copytree(source,target)
    alert_path=target/f'alerts/{RID}.ndjson.gz'
    with gzip.open(alert_path,'rt',encoding='utf-8') as f:alerts=[json.loads(s) for s in f]
    count=0
    for alert in alerts:
        if 'serviceaccount_policy_deviation' in alert['high']:
            alert['high']=['sensitive_file_permission' if r=='serviceaccount_policy_deviation' else r for r in alert['high']]
            count+=1
    if count!=61:raise ValueError('Unexpected source case; refuse unsupported mutation')
    with gzip.open(alert_path,'wt',encoding='utf-8') as f:
        for alert in alerts:f.write(json.dumps(alert)+'\n')
    incident_path=target/f'incidents/{RID}.json';incidents=read(incident_path)
    for incident in incidents:
        if incident['rule']=='serviceaccount_policy_deviation':incident['rule']='sensitive_file_permission'
    incident_path.write_text(json.dumps(incidents,indent=2)+'\n',encoding='utf-8')
    # Even a self-consistent, re-hashed copy must fail semantic verification.
    def rehash():
        files=sorted(p for p in target.rglob('*') if p.is_file() and p.name!='SHA256SUMS')
        (target/'SHA256SUMS').write_text(''.join(sha(p)+'  '+p.relative_to(target).as_posix()+'\n' for p in files),encoding='utf-8')
    rehash();verify_sums(target)
    proc=subprocess.run([sys.executable,str(HERE/'audit_v21.py'),'--output',str(target)],capture_output=True,text=True)
    if proc.returncode:raise ValueError('Old auditor did not complete: '+proc.stderr[-2000:])
    old=read(target/'independent-audit.json')
    if not old['passed']:raise ValueError('Old auditor unexpectedly rejected copy')
    rehash();verify_sums(target)
    case=next(c for c in read(DATA/'run-registry.json') if c['run_id']==RID)
    caught=None
    try:verify_case(DATA,case,target,read(target/'policy.json'),read(HERE/'results/v1/fitted.json'))
    except ValueError as err:caught=str(err)
    if not caught or 'decision/reason' not in caught:raise ValueError('Semantic rejection was not the expected wrong-reason failure: '+str(caught))
    after={p.relative_to(source).as_posix():sha(p) for p in source.rglob('*') if p.is_file()}
    if original!=after:raise ValueError('Original release changed')
    report={'passed':True,'experiment':'wrong valid high-rule tag, same alarm counts, matching incident tags, internally consistent checksums',
            'mutated_run_id':RID,'mutated_native_alerts':count,'old_count_incident_auditor_accepted':True,
            'semantic_reference_rejected':True,'rejection':caught,'original_release_preserved':True,
            'original_release_files_verified':len(original),'mutant_case_only_semantic_check':True,
            'completed_at_utc':datetime.now(timezone.utc).isoformat(),
            'experiment_sha256':sha(Path(__file__)),'old_auditor_sha256':sha(HERE/'audit_v21.py'),
            'semantic_gate_sha256':sha(HERE/'semantic_release_gate.py'),'reference_sha256':sha(HERE/'semantic_reference.py')}
    args.report.parent.mkdir(parents=True,exist_ok=True)
    args.report.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report))


if __name__=='__main__':main()
