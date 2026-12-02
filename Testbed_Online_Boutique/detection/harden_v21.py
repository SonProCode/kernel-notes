"""v2.1 hardening. Reuses the frozen v2 replay with explicit engine injection.

Original v1/v2 source and results are preserved. All scores remain known-data
regression; this version does not create a new blind test.
"""
import argparse
import copy
from datetime import datetime,timezone
import json
from pathlib import Path
import re
import improve_v2 as base

HERE=Path(__file__).resolve().parent
NS=10**9
BaseEngine=base.Engine
BaseIncidents=base.Incidents
KNOWN_HIGH={'serviceaccount_policy_deviation','sensitive_file_permission','shell_descendant_network_tool','declared_service_edge'}


def timestamp_ns(value):
    match=re.fullmatch(r'(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d{1,9}))?(Z|[+-]\d\d:\d\d)',value or '')
    if not match:raise ValueError('Invalid RFC3339 timestamp')
    dt=datetime.fromisoformat(match[1]+match[3].replace('Z','+00:00')).astimezone(timezone.utc)
    delta=dt-datetime(1970,1,1,tzinfo=timezone.utc)
    return (delta.days*86400+delta.seconds)*NS+int((match[2] or '').ljust(9,'0'))


def validate_event(e):
    if not isinstance(e.get('pod_uid'),str) or not e['pod_uid'].strip():raise ValueError('Pod UID is mandatory; refuse ambiguous correlation')
    if not isinstance(e.get('namespace'),str) or not e['namespace'].strip():raise ValueError('Namespace is mandatory')
    t=e.get('timestamp_ns')
    if isinstance(t,bool) or not isinstance(t,int) or t<0:raise ValueError('timestamp_ns must be a nonnegative integer')
    if e.get('event_type') not in {'process_exec','process_exit','tcp_connect_attempt','tcp_send','file_read_permission'}:raise ValueError('Unsupported event_type')
    for key in ['binary','file_path','exec_id','parent_exec_id','source_service_role','destination_service']:
        if e.get(key) is not None and not isinstance(e[key],str):raise ValueError('Invalid '+key)


class Engine(BaseEngine):
    def __init__(self,policy,model,identities):
        unknown=set(policy['high_rules'])-KNOWN_HIGH
        if unknown:raise ValueError('Unsupported high rules: '+','.join(sorted(unknown)))
        super().__init__(policy,model,identities)
        self.enabled=set(policy['high_rules'])
        self.pod_namespaces={}

    def predict(self,e):
        validate_event(e) # Reject bad input before changing graph or timestamps.
        uid=e['pod_uid'];namespace=e['namespace']
        previous=self.pod_namespaces.get(uid)
        if previous is not None and previous!=namespace:raise ValueError('One Pod UID cannot change namespace')
        if self.last is not None and e['timestamp_ns']<self.last:raise ValueError('Out-of-order event')
        self.pod_namespaces[uid]=namespace
        high,notices,coverage=super().predict(e)
        if 'declared_service_edge' in base.v1.event_rules(e,self.model):high.append('declared_service_edge')
        return sorted(set(high)&self.enabled),notices,coverage


class Incidents(BaseIncidents):
    def add(self,e,rule,level,ref):
        validate_event(e)
        key=(e['pod_uid'],rule,e.get('destination_service') or '',level)
        active=self.open.get(key)
        if active is not None and e['timestamp_ns']<active['last_ns']:raise ValueError('Incident event is out of order')
        super().add(e,rule,level,ref)


def policy():
    p=copy.deepcopy(base.v1.read(HERE/'policy-v2.json'))
    p['version']='gd5-context-rules-v2.1'
    p['high_rules'].append('declared_service_edge')
    p['hardening']=['restore v1 known-role edge rule','reject missing UID/namespace before graph mutation','honor high_rules enablement','reject reversed incident timestamps','RFC3339 exact nanoseconds']
    return p


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=HERE/'results/v2.1')
    args=parser.parse_args();out=args.output.resolve()
    base.v1.need(not out.exists(),'Use a fresh output path')
    p=policy();model=base.v1.read(HERE/'results/v1/fitted.json');locked=base.v1.read(HERE/'results/v1/locked.json')
    data=base.DATA
    # Re-validate dataset and link it to the original fitted model.
    for line in (data/'SHA256SUMS').read_text(encoding='utf-8').splitlines():
        h,n=line.split('  ',1);base.v1.need(base.v1.sha(data/n)==h,'Dataset hash mismatch: '+n)
    base.v1.need(base.v1.sha(data/'dataset-manifest.json')==model['dataset_manifest_sha256'],'Different v1 dataset')
    preserved={}
    for version in ('v1','v2'):
        folder=HERE/'results'/version
        for path in folder.rglob('*'):
            if path.is_file():preserved[path.relative_to(HERE).as_posix()]=base.v1.sha(path)
    code={n:base.v1.sha(HERE/n) for n in ['harden_v21.py','improve_v2.py','policy-v2.json','detect.py']}
    base.v1.save(out/'frozen.json',{'policy':p,'code':code,'preserved_results':preserved,'window_candidate':locked['candidate'],
        'data_checksum_manifest_sha256':base.v1.sha(data/'SHA256SUMS'),'evaluation_class':'known-data regression; not a new blind test',
        'runner':'Frozen v2 replay with Engine, Incidents and timestamp parser injected explicitly by v2.1'})
    base.v1.save(out/'policy.json',p)
    for folder in ['alerts','identities','incidents']:(out/folder).mkdir()
    # Injection affects this process only, never the old source/results.
    base.Engine=Engine;base.Incidents=Incidents;base.ns=timestamp_ns
    reports=[]
    for case in base.v1.read(data/'run-registry.json'):
        report=base.replay(data,case,p,model,out);reports.append(report)
        print('v2.1 '+str(len(reports))+'/24 '+case['run_id'],flush=True)
    aux=base.LAB/'derived/gd5-admin-known-20261130'
    admin=base.replay(aux,base.v1.read(aux/'run-registry.json')[0],p,model,out)
    base.v1.save(out/'regression.json',reports);base.v1.save(out/'known-admin.json',admin)
    base.v1.save(out/'frozen-window-regression.json',base.v1.read(HERE/'results/v2/frozen-window-regression.json'))
    for rel,h in preserved.items():base.v1.need(base.v1.sha(HERE/rel)==h,'Historical result changed: '+rel)
    for rel,h in code.items():base.v1.need(base.v1.sha(HERE/rel)==h,'Code changed during replay')
    base.v1.save(out/'manifest.json',{'status':'regression_complete','version':'v2.1','cases':24,'auxiliary_cases':1,
             'v1_v2_preserved':True,'thresholds_retuned':False,'new_blind_test':False})


if __name__=='__main__':main()
