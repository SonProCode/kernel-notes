"""Independent feature audit of the known-admin supplement, never main training."""
from collections import defaultdict
import gzip
import itertools
import json
from pathlib import Path
import tarfile
import numpy as np
import pyarrow.parquet as pq
import strict_audit as a

data=a.LAB/'derived/gd5-admin-known-20261130'
rid='s0-s5-control-20261125T115338Z-2022595'
run=a.LAB/'runs'/rid
for name,h in a.read(data/'input-checksums.json').items():a.need(a.sha(run/name)==h,'Auxiliary input hash')
for s in (data/'SHA256SUMS').read_text().splitlines():
    h,name=s.split('  ',1);a.need(a.sha(data/name)==h,'Auxiliary artifact hash')
groups=defaultdict(list)
with gzip.open(data/f'canonical/{rid}.ndjson.gz','rt',encoding='utf-8') as cf,gzip.open(data/f'ground-truth/events/{rid}.ndjson.gz','rt',encoding='utf-8') as gf:
    pairs=[(json.loads(x),json.loads(y)) for x,y in zip(cf,gf)]
with tarfile.open(run/'dataset.tar.gz','r:gz') as archive:
    source=[json.loads(s) for s in archive.extractfile('normalized.ndjson')]
a.need(len(source)==len(pairs)==10435,'Auxiliary count')
for r,(e,g) in zip(source,pairs):
    a.need((r['raw_file'],r['raw_line'],r['label'],r['timestamp'])==(e['raw_file'],e['raw_line'],g['label'],e['timestamp_original']),'Auxiliary original label/reference')
    groups[e['pod_uid']].append((e,g))
for events in groups.values():events.sort(key=lambda eg:eg[0]['timestamp_ns'])
counts={}
for cfg,(w,step) in a.CONFIGS.items():
    stem=f'{cfg}/auxiliary/{rid}.parquet'
    rows=pq.read_table(data/'windows'/stem).to_pylist()
    labels=pq.read_table(data/'ground-truth/windows'/stem).to_pylist()
    bypod=defaultdict(list)
    for r,g in zip(rows,labels):
        a.need(r['sample_id']==g['sample_id'],'Auxiliary window alignment');bypod[r['pod_uid']].append((r,g))
    for pod,items in bypod.items():
        lo=np.array([r['start_ns'] for r,g in items],dtype=np.int64)
        hi=np.array([r['end_ns'] for r,g in items],dtype=np.int64)
        computed,expected_labels=a.all_features(groups[pod],lo,hi,w)
        for col,v in computed.items():a.same([r[col] for r,g in items],v,'Auxiliary '+cfg+'/'+col)
        for label,v in expected_labels.items():a.same([g[label+'_events'] for r,g in items],v,'Auxiliary label count')
    counts[cfg]=len(rows)
report={'passed':True,'main_cohort_member':False,'used_for_training':False,'source_events':len(source),'windows_checked':counts,'feature_values_recomputed':sum(counts.values())*25,
        'legacy_limitation':'Original auxiliary pilot has no collection-time archive-integrity report; this audit does not invent one',
        'auditor_sha256':a.sha(Path(__file__)),'feature_auditor_sha256':a.sha(Path(a.__file__))}
out=a.LAB/'data-prep/published/strict-auxiliary-audit.json'
out.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
print(json.dumps(report))
