"""Contextual v2, development regression only. Preserves v1 and prepared data."""
import argparse
from collections import Counter,defaultdict
import gzip
import hashlib
import json
from pathlib import Path,PurePosixPath
import itertools
from datetime import datetime,timezone
import detect as v1

HERE=Path(__file__).resolve().parent
LAB=HERE.parent
DATA=LAB/'derived/gd5-prep-v1'
NS=10**9
OBSERVED=('timestamp_ns','event_type','binary','file_path','exec_id','parent_exec_id','pod_uid','namespace','destination_service','source_service_role')


def ns(s):
    # Kubernetes metadata timestamps below have second precision; no float conversion.
    dt=datetime.fromisoformat(s.replace('Z','+00:00')).astimezone(timezone.utc)
    delta=dt-datetime(1970,1,1,tzinfo=timezone.utc)
    return (delta.days*86400+delta.seconds)*NS+delta.microseconds*1000


def identity_map(run):
    before=v1.read(run/'boutique-before.json')['items']
    after={p['metadata']['uid']:p for p in v1.read(run/'boutique-after.json')['items'] if p['kind']=='Pod'}
    identities={};rejected=[]
    for p in before:
        if p['kind']!='Pod':continue
        uid=p['metadata']['uid'];other=after.get(uid)
        subject=(p['metadata']['namespace'],p['spec'].get('serviceAccountName'))
        other_subject=(other['metadata']['namespace'],other['spec'].get('serviceAccountName')) if other else None
        if not subject[1] or subject!=other_subject:
            rejected.append(uid);continue
        deletions=[ns(x['metadata']['deletionTimestamp']) for x in [p,other] if x['metadata'].get('deletionTimestamp')]
        identities[uid]={'subject':list(subject),'created_ns':ns(p['metadata']['creationTimestamp']),
                         'deleted_ns':min(deletions) if deletions else None}
    return identities,rejected


class Engine:
    def __init__(self,policy,model,identities):
        self.policy,self.model,self.identities=policy,model,identities
        self.graph={};self.last=None

    def predict(self,e):
        now=e['timestamp_ns']
        if self.last is not None and now<self.last:raise ValueError('Causal replay requires sorted timestamps')
        self.last=now
        uid=e.get('pod_uid');exec_id=e.get('exec_id')
        if exec_id:
            self.graph[(uid,exec_id)]=(e.get('binary'),e.get('parent_exec_id'),now)
        notices=[r for r in v1.event_rules(e,self.model) if r in self.policy['notice_rules']]
        high=[];coverage={}
        if e['event_type']=='file_read_permission' and e.get('file_path'):
            high.append('sensitive_file_permission')
        if e['event_type'] in ('tcp_connect_attempt','tcp_send') and e.get('destination_service')==self.policy['protected_service']:
            identity=self.identities.get(uid)
            valid=bool(identity and e.get('namespace')==identity['subject'][0] and identity['created_ns']<=now and (identity['deleted_ns'] is None or now<identity['deleted_ns']))
            coverage['protected_service_identity_known']=valid
            if valid and identity['subject'] not in self.policy['allowed_source_subjects']:
                high.append('serviceaccount_policy_deviation')
        if e['event_type']=='process_exec' and PurePosixPath(e.get('binary') or '').name in v1.TOOLS:
            parent=e.get('parent_exec_id');seen=set()
            for _ in range(self.policy['max_parent_hops']):
                if not parent or parent in seen:break
                seen.add(parent)
                node=self.graph.get((uid,parent))
                if not node:break
                binary,parent,when=node
                if 0<=now-when<=self.policy['shell_lookback_seconds']*NS and PurePosixPath(binary or '').name in v1.SHELLS:
                    high.append('shell_descendant_network_tool');break
        return high,notices,coverage


class Incidents:
    def __init__(self,seconds):self.gap=seconds*NS;self.open={};self.records=[]
    def add(self,e,rule,level,ref):
        key=(e['pod_uid'],rule,e.get('destination_service') or '',level)
        active=self.open.get(key)
        if active is None or e['timestamp_ns']-active['last_ns']>self.gap:
            active={'pod_uid':e['pod_uid'],'rule':rule,'level':level,'destination_service':e.get('destination_service'),
                    'first_ns':e['timestamp_ns'],'last_ns':e['timestamp_ns'],'observed_events':0,'first_ref':ref,'last_ref':ref}
            self.records.append(active);self.open[key]=active
        active['last_ns']=e['timestamp_ns'];active['observed_events']+=1;active['last_ref']=ref


def replay(data,case,policy,model,out):
    rid=case['run_id'];run=LAB/'runs'/rid
    identities,rejected=identity_map(run)
    v1.save(out/'identities'/f'{rid}.json',{'source':'trusted Pod snapshots; no receipts/actor manifest','identities':identities,'rejected_uids':rejected,
                'before_sha256':v1.sha(run/'boutique-before.json'),'after_sha256':v1.sha(run/'boutique-after.json')})
    bounds=v1.read(data/f'reports/runs/{rid}.json')
    items=[]
    for e,g in v1.pairs(data,case):
        items.append(({k:e.get(k) for k in OBSERVED},g['label'],{'raw_file':e['raw_file'],'raw_line':e['raw_line']}))
    items.sort(key=lambda item:item[0]['timestamp_ns'])
    engine=Engine(policy,model,identities);incidents=Incidents(policy['dedup_seconds'])
    high_counts=Counter();notice_counts=Counter();coverage=Counter();rules=Counter();first_attack=None;first_hit=None
    with gzip.open(out/'alerts'/f'{rid}.ndjson.gz','wt',encoding='utf-8') as f:
        for e,label,ref in items:
            high,notices,cov=engine.predict(e) # label and ref never passed to predictor
            if not bounds['evaluation_start_ns']<=e['timestamp_ns']<bounds['evaluation_end_ns']:continue
            v1.score(high_counts,label,bool(high));v1.score(notice_counts,label,bool(notices))
            if cov:
                coverage['protected_service_events']+=1
                coverage['identity_known' if cov['protected_service_identity_known'] else 'identity_unknown_abstained']+=1
            if label=='attack':
                first_attack=min(first_attack or e['timestamp_ns'],e['timestamp_ns'])
                if high:first_hit=min(first_hit or e['timestamp_ns'],e['timestamp_ns'])
            if high or notices:
                f.write(json.dumps({'timestamp_ns':e['timestamp_ns'],'pod_uid':e['pod_uid'],'high':high,'notices':notices,'ref':ref})+'\n')
                rules.update(high)
                for level,fired in [('high',high),('notice',notices)]:
                    for rule in fired:incidents.add(e,rule,level,ref)
    # Count predictions before dedup. Incidents do NOT change event TP/FP/FN.
    v1.save(out/'incidents'/f'{rid}.json',incidents.records)
    return {'run_id':rid,'family':case['family'],'variant':case['variant'],'original_split':case['split'],
            'evaluation_class':'known-data regression','high_metrics':v1.metric(high_counts),'notice_metrics':v1.metric(notice_counts),
            'identity_coverage':dict(coverage),'high_rule_event_matches':dict(rules),'incident_counts':dict(Counter(r['level'] for r in incidents.records)),
            'first_attack_ns':first_attack,
            'attack_run_high_detected':bool(high_counts['tp']) if first_attack is not None else None,
            'offline_event_time_offset_seconds':(first_hit-first_attack)/NS if first_hit is not None else None}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,default=HERE/'results/v2');a=p.parse_args()
    out=a.output.resolve();v1.need(not out.exists(),'Use fresh output version; never overwrite v1/v2')
    policy=v1.read(HERE/'policy-v2.json');model=v1.read(HERE/'results/v1/fitted.json');locked=v1.read(HERE/'results/v1/locked.json')
    # Freeze all settings before regression scoring; no threshold optimization in v2.
    for line in (DATA/'SHA256SUMS').read_text(encoding='utf-8').splitlines():
        h,n=line.split('  ',1);v1.need(v1.sha(DATA/n)==h,'Dataset checksum mismatch: '+n)
    v1_hashes={q.relative_to(HERE/'results/v1').as_posix():v1.sha(q) for q in (HERE/'results/v1').iterdir() if q.is_file()}
    v1.save(out/'frozen.json',{'policy':policy,'code':{'improve_v2.py':v1.sha(Path(__file__)),'policy-v2.json':v1.sha(HERE/'policy-v2.json'),'detect.py':v1.sha(HERE/'detect.py')},
            'v1_result_hashes':v1_hashes,'v1_candidate':locked['candidate'],'data_checksum_manifest_sha256':v1.sha(DATA/'SHA256SUMS'),
            'evaluation_class':'Development regression: original test and auxiliary were already seen; no new independent holdout'})
    (out/'alerts').mkdir();(out/'identities').mkdir();(out/'incidents').mkdir()
    reports=[]
    for case in v1.read(DATA/'run-registry.json'):
        r=replay(DATA,case,policy,model,out);reports.append(r)
        print('Regression '+r['run_id']+' high TP='+str(r['high_metrics']['tp'])+' FP='+str(r['high_metrics']['fp']),flush=True)
    aux=LAB/'derived/gd5-admin-known-20261130'
    admin=replay(aux,v1.read(aux/'run-registry.json')[0],policy,model,out)
    v1.save(out/'regression.json',reports);v1.save(out/'known-admin.json',admin)
    # Reuse the FROZEN v1 window decision on every split, not select a new one.
    window_reports={}
    for split in ('train','validation','test'):
        cases=[c for c in v1.read(DATA/'run-registry.json') if c['split']==split]
        first_attacks={r['run_id']:r['first_attack_ns'] for r in reports}
        window_reports[split]=v1.evaluate_windows(DATA,cases,locked['candidate'],first_attacks)
    v1.save(out/'frozen-window-regression.json',window_reports)
    for rel,h in v1_hashes.items():v1.need(v1.sha(HERE/'results/v1'/rel)==h,'v1 was modified')
    v1.save(out/'manifest.json',{'status':'regression_complete','new_blind_test':False,'original_v1_unchanged':True,'thresholds_retuned':False,
                'main_cases':24,'supplemental_cases':1,'policy_sha256':v1.sha(HERE/'policy-v2.json'),
                'limitations':policy['limits'],'evaluation_class':policy['evaluation_class']})
    print(json.dumps({'status':'regression_complete','main_cases':24,'admin_high_fp':admin['high_metrics']['fp'],'admin_notice_fp':admin['notice_metrics']['fp']}))


if __name__=='__main__':main()
