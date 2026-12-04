"""Independent bounded lease rollback; never deletes a replacement policy."""
import json,sys,time
from pathlib import Path
from gd6_common import delete_policy,k,save

if __name__=='__main__':
    path=Path(sys.argv[1]);lease=json.loads(path.read_text())
    if not json.loads(k('-n','boutique','get','networkpolicies','-o','json'))['items']:
        raise SystemExit(0)
    names=json.loads(k('-n','boutique','get','networkpolicies','-o','json'))['items']
    if not any(p['metadata']['name']==lease['policy_name'] for p in names):raise SystemExit(0)
    delete_policy(lease['policy_name'],lease['policy_uid'],lease['owner'])
    save(path.with_name(path.stem+'-expired.json'),{'expired_at_ns':time.time_ns(),'policy_uid':lease['policy_uid'],'rollback':'UID-conditional deletion'})
