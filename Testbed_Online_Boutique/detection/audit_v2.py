"""Independent scoring/evidence audit of v2; no predictor invocation."""
from collections import Counter
import gzip,json,hashlib,itertools
from pathlib import Path

HERE=Path(__file__).resolve().parent
LAB=HERE.parent
OUT=HERE/'results/v2'
read=lambda p:json.loads(p.read_text(encoding='utf-8'))
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
freeze=read(OUT/'frozen.json')
for n,h in freeze['code'].items():assert sha(HERE/n)==h,('code changed',n)
for n,h in freeze['v1_result_hashes'].items():assert sha(HERE/'results/v1'/n)==h,('v1 changed',n)
DATA=LAB/'derived/gd5-prep-v1'
assert sha(DATA/'SHA256SUMS')==freeze['data_checksum_manifest_sha256']
reports=read(OUT/'regression.json')
cases=read(DATA/'run-registry.json')
aux=LAB/'derived/gd5-admin-known-20261130'
jobs=[(DATA,c,r) for c,r in zip(cases,reports)]
jobs.append((aux,read(aux/'run-registry.json')[0],read(OUT/'known-admin.json')))
verified=[]
for data,case,report in jobs:
    rid=case['run_id']
    assert report['run_id']==rid
    with gzip.open(OUT/f'alerts/{rid}.ndjson.gz','rt',encoding='utf-8') as f:alerts=[json.loads(s) for s in f]
    lookup={(a['ref']['raw_file'],a['ref']['raw_line']):a for a in alerts}
    assert len(lookup)==len(alerts),'duplicate native event alert'
    counters={level:Counter() for level in ['high','notices']};matched=set();last=None
    for a in alerts:
        assert last is None or a['timestamp_ns']>=last
        last=a['timestamp_ns']
    bounds=read(data/f'reports/runs/{rid}.json')
    with gzip.open(data/f'canonical/{rid}.ndjson.gz','rt',encoding='utf-8') as ef,gzip.open(data/f'ground-truth/events/{rid}.ndjson.gz','rt',encoding='utf-8') as gf:
        for x,y in itertools.zip_longest(ef,gf):
            assert x is not None and y is not None
            e,g=json.loads(x),json.loads(y)
            if not bounds['evaluation_start_ns']<=e['timestamp_ns']<bounds['evaluation_end_ns']:continue
            key=(e['raw_file'],e['raw_line']);a=lookup.get(key)
            if a:
                assert a['timestamp_ns']==e['timestamp_ns'] and a['pod_uid']==e['pod_uid']
                matched.add(key)
            for level,cnt in counters.items():
                pred=bool(a and a[level]);label=g['label'];cnt['total']+=1
                if label=='unknown':cnt['unknown']+=1;cnt['unknown_alerts']+=pred
                elif label=='normal':cnt['fp' if pred else 'tn']+=1
                elif label=='attack':cnt['tp' if pred else 'fn']+=1
                else:raise ValueError(label)
    assert matched==set(lookup),'Unscored alert'
    for level,cnt in counters.items():
        expected=report['high_metrics' if level=='high' else 'notice_metrics']
        for key in ['total','tp','fp','tn','fn','unknown','unknown_alerts']:assert cnt[key]==expected.get(key,0),(rid,level,key)
    incidents=read(OUT/f'incidents/{rid}.json')
    for level,name in [('high','high'),('notice','notices')]:
        assert sum(i['observed_events'] for i in incidents if i['level']==level)==sum(len(a[name]) for a in alerts),'Dedup evidence conservation'
    identities=read(OUT/f'identities/{rid}.json')
    for when in ['before','after']:assert identities[when+'_sha256']==sha(LAB/f'runs/{rid}/boutique-{when}.json')
    verified.append({'run_id':rid,'event_metrics_recomputed':True,'alerts':len(alerts),'incidents':len(incidents)})
    print('Audit '+str(len(verified))+'/25 '+rid,flush=True)
# Compare the original test window result: v2 did not retune the window model.
old=read(HERE/'results/v1/test-windows.json')
new=read(OUT/'frozen-window-regression.json')['test']
assert old['candidate']==new['candidate'] and old['overall']==new['overall']
result={'passed':True,'runs':verified,'v1_unchanged':True,'window_thresholds_and_test_scores_unchanged':True,
        'native_event_metrics_before_dedup':True,'dedup_evidence_counts_preserved':True,'unit_tests':25,
        'auditor_sha256':sha(Path(__file__)),'evaluation_class':'known-data development regression; no new blind test'}
(OUT/'independent-audit.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
print(json.dumps({k:v for k,v in result.items() if k!='runs'}))
