"""Read guard-test evidence and check opt-out receipts and independent TTL result.

Stale-UID and wrong-delete rejection booleans come from the real API test runner;
they are not reconstructed from a complete API audit trail.
"""
import argparse,hashlib,json
from pathlib import Path

def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def need(v,m):
    if not v:raise ValueError(m)

def audit(p):
    a=read(p/'acceptance.json');need(a['passed'],'Guard runner failed')
    for key in ['optout_alerts_but_no_action','stale_source_uid_rejected','wrong_policy_uid_api_delete_rejected','independent_ttl_expiry_verified']:need(a[key],'Guard failed: '+key)
    src=read(p/'source-pod.json');need(src['metadata']['annotations']['lab.kernel-notes.io/allow-quarantine']=='false','Opt-out snapshot missing')
    ds=[json.loads(s) for s in (p/'decisions.ndjson').read_text().splitlines()]
    need(ds and ds[0]['action']=='abstain_outside_optin_scope','First opt-out abstention missing')
    need(all(r['source_uid']==src['metadata']['uid'] and r['action'] in ['observe','abstain_outside_optin_scope'] and 'lease' not in r for r in ds),'Opt-out created an action')
    receipts=[json.loads(s) for s in (p/'optout-source.ndjson').read_text().splitlines()]
    need(len(receipts)==5 and all(r['code']=='OK' and r['transaction_id'] for r in receipts),'Opt-out connectivity changed')
    wanted={r['raw_sha256'] for r in ds};found=set()
    for f in p.glob('raw-*.ndjson'):
        for line in f.open(encoding='utf-8'):
            h=hashlib.sha256(line.encode()).hexdigest()
            if h in wanted:
                r=json.loads(line);need(r['process_kprobe']['process']['pod']['uid']==src['metadata']['uid'],'Raw UID differs');found.add(h)
    need(found==wanted,'Opt-out raw evidence missing')
    lease=read(p/'ttl-lease.json');expired=read(p/(lease['policy_name']+'-lease-expired.json'));pol=read(p/'ttl-policy.json')
    need(lease['subject_uid']!=src['metadata']['uid'],'Pod name reuse did not create a new UID')
    need(expired['policy_uid']==lease['policy_uid']==pol['metadata']['uid'],'TTL reaper removed different UID')
    delay=(expired['expired_at_ns']-lease['ack_ns'])/1e9;need(5<=delay<25,'TTL expiry outside finite test bound')
    need(not read(p/'adapter-stats.json')['error'],'Collector failed')
    return {'passed':True,'run_id':p.name,'native_optout_alerts_checked':len(ds),'optout_rpc_success':5,'independent_ttl_seconds_observed':delay,'policy_uid_checked':lease['policy_uid'],
            'stale_uid_and_wrong_delete_api_tests_passed':True,'limit':'Rejection tests rely on pinned runner execution/acceptance; not a full API audit log','auditor_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('run',type=Path);ap.add_argument('--report',type=Path,required=True);a=ap.parse_args();r=audit(a.run);a.report.write_bytes((json.dumps(r,indent=2)+'\n').encode());print(json.dumps(r))
