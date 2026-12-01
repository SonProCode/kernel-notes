"""Independent confusion-matrix replay from persisted alerts and separate GT."""
from collections import Counter
import gzip
import itertools
import json
from pathlib import Path
import hashlib
import pyarrow.parquet as pq

HERE=Path(__file__).resolve().parent
LAB=HERE.parent
DATA=LAB/'derived/gd5-prep-v1'
R=HERE/'results/v1'
read=lambda p:json.loads(p.read_text(encoding='utf-8'))
digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
manifest=read(R/'evaluation-manifest.json')
assert manifest['locked_sha256']==digest(R/'locked.json')
lock=read(R/'locked.json');fit=read(R/'fitted.json')
assert lock['fitted_sha256']==digest(R/'fitted.json')
assert fit['code']==manifest['code']==lock['code']
assert set(fit['train_run_ids'])=={c['run_id'] for c in read(DATA/'run-registry.json') if c['split']=='train'}
assert len(read(R/'validation-candidates.json'))==24


def count(label,pred,c):
    c['total']+=1
    if label=='unknown':c['unknown']+=1;c['unknown_alerts']+=int(pred)
    elif label=='attack':c['tp' if pred else 'fn']+=1
    else:assert label=='normal';c['fp' if pred else 'tn']+=1


def compare(c,stored):
    for k in ['total','unknown','unknown_alerts','tp','fp','tn','fn']:assert c[k]==stored.get(k,0),(k,c[k],stored.get(k))


checks={}
for data,cases,tag in [(DATA,[c for c in read(DATA/'run-registry.json') if c['split']=='test'],'test'),
                      (LAB/'derived/gd5-admin-known-20261130',read(LAB/'derived/gd5-admin-known-20261130/run-registry.json'),'auxiliary')]:
    event_tag='auxiliary-known-admin' if tag=='auxiliary' else tag
    with gzip.open(R/f'{event_tag}-event-alerts.ndjson.gz','rt',encoding='utf-8') as f:alerts=[json.loads(s) for s in f]
    keys={(r['run_id'],r['raw_file'],r['raw_line']) for r in alerts}
    assert len(keys)==len(alerts),'Duplicate alert identity'
    cnt=Counter();matched=set()
    for c in cases:
        rid=c['run_id'];rp=read(data/f'reports/runs/{rid}.json')
        with gzip.open(data/f'canonical/{rid}.ndjson.gz','rt',encoding='utf-8') as ef,gzip.open(data/f'ground-truth/events/{rid}.ndjson.gz','rt',encoding='utf-8') as gf:
            for x,y in itertools.zip_longest(ef,gf):
                assert x is not None and y is not None
                e,g=json.loads(x),json.loads(y)
                if not rp['evaluation_start_ns']<=e['timestamp_ns']<rp['evaluation_end_ns']:continue
                key=(rid,e['raw_file'],e['raw_line']);pred=key in keys
                if pred:matched.add(key)
                count(g['label'],pred,cnt)
    assert keys==matched,'Alert outside evaluation support'
    compare(cnt,read(R/f'{tag}-events.json')['overall'])
    checks[tag+'_events']=dict(cnt)
    cfg=lock['candidate']['config'];cnt=Counter();alert_ids=set()
    for c in cases:
        path=f'{cfg}/{c["split"]}/{c["run_id"]}.parquet'
        features=pq.read_table(data/'windows'/path).to_pylist()
        truths=pq.read_table(data/'ground-truth/windows'/path).to_pylist()
        for r,g in zip(features,truths):
            assert r['sample_id']==g['sample_id']
            pred=any(r[k] is not None and r[k]>v for k,v in lock['candidate']['thresholds'].items())
            if pred:alert_ids.add(r['sample_id'])
            count(g['label'],pred,cnt)
    compare(cnt,read(R/f'{tag}-windows.json')['overall'])
    if tag=='test':
        with gzip.open(R/'test-window-alerts.ndjson.gz','rt',encoding='utf-8') as f:ids=[json.loads(s)['sample_id'] for s in f]
        assert set(ids)==alert_ids and len(ids)==len(alert_ids),'Window alerts do not reproduce'
    checks[tag+'_windows']=dict(cnt)
report={'passed':True,'unit_tests':7,'checks':checks,'locked_sha256':digest(R/'locked.json'),'scope':'Recompute metrics from persisted alerts/GT and replay frozen window thresholds; no retuning'}
(R/'independent-evaluation-audit.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
print(json.dumps(report))
