"""Recompute all frozen R5 window confusion matrices without predictor calls.

No fitting or candidate selection. Labels are used only after prediction.
"""
from collections import Counter
from datetime import datetime,timezone
import json,math
from pathlib import Path
import pyarrow.parquet as pq
from semantic_release_gate import HERE,LAB,DATA,read,sha,write_report
from semantic_reference import require


def check_metrics(counts,saved):
    for key in ['total','tp','fp','tn','fn','unknown','unknown_alerts']:
        require(counts[key]==saved.get(key,0),'Window count mismatch: '+key)
    tp,fp,tn,fn=[counts[k] for k in ['tp','fp','tn','fn']]
    for key,num,den in [('precision',tp,tp+fp),('recall',tp,tp+fn),('fpr',fp,fp+tn),('f1',2*tp,2*tp+fp+fn)]:
        expected=num/den if den else None
        require(saved[key] is None if expected is None else saved[key] is not None and math.isclose(expected,saved[key],rel_tol=1e-12),'Window ratio mismatch: '+key)


def evaluate():
    out=HERE/'results/v2.1';frozen=read(out/'frozen.json')
    for name in ['results/v1/locked.json','results/v2/frozen-window-regression.json','results/v1/auxiliary-windows.json']:
        require(sha(HERE/name)==frozen['preserved_results'][name],'Frozen reference changed')
    saved=read(out/'frozen-window-regression.json')
    require(saved==read(HERE/'results/v2/frozen-window-regression.json'),'Window output changed')
    candidate=read(HERE/'results/v1/locked.json')['candidate']
    require(candidate['candidate_id']=='R5-max-x1','Unexpected locked candidate')
    jobs=[(DATA,c) for c in read(DATA/'run-registry.json')]
    aux=LAB/'derived/gd5-admin-known-20261130';jobs.extend((aux,c) for c in read(aux/'run-registry.json'))
    verified=[];split_counts={s:Counter() for s in ['train','validation','test']}
    for data,case in jobs:
        rid=case['run_id'];stem=f'R5/{case["split"]}/{rid}.parquet';index={}
        for line in (data/'SHA256SUMS').read_text(encoding='utf-8').splitlines():
            digest,name=line.split('  ',1);index[name]=digest
        for name in ['windows/'+stem,'ground-truth/windows/'+stem]:require(sha(data/name)==index[name],'Window source changed')
        # Prediction reads only feature columns. GT is joined afterwards.
        features=pq.read_table(data/'windows'/stem,columns=['sample_id']+list(candidate['thresholds'])).to_pylist()
        predictions={r['sample_id']:any(r[k] is not None and math.isfinite(r[k]) and r[k]>threshold for k,threshold in candidate['thresholds'].items()) for r in features}
        require(len(predictions)==len(features),'Duplicate window sample_id')
        truth=pq.read_table(data/'ground-truth/windows'/stem,columns=['sample_id','label']).to_pylist()
        require(len(truth)==len(predictions) and {r['sample_id'] for r in truth}==set(predictions),'Window label identity/count mismatch')
        counts=Counter()
        for row in truth:
            label=row['label'];pred=predictions[row['sample_id']];counts['total']+=1
            if label=='unknown':counts['unknown']+=1;counts['unknown_alerts']+=int(pred)
            elif label in ['normal','attack']:counts[('fp' if pred else 'tn') if label=='normal' else ('tp' if pred else 'fn')]+=1
            else:raise ValueError('Invalid window label')
        report=read(HERE/'results/v1/auxiliary-windows.json')['runs'][0] if data==aux else next(r for r in saved[case['split']]['runs'] if r['run_id']==rid)
        check_metrics(counts,report['metrics'])
        if data==DATA:split_counts[case['split']].update(counts)
        verified.append({'run_id':rid,'windows':len(features),'metrics_verified':True})
    for split,counts in split_counts.items():
        require(saved[split]['candidate']==candidate,'Window candidate changed')
        check_metrics(counts,saved[split]['overall'])
    require(len(verified)==25,'Wrong window cohort')
    return {'passed':True,'status':'complete','cases':verified,'window_rows_verified':sum(c['windows'] for c in verified),
            'candidate':candidate,'thresholds_retuned':False,'production_predictor_imported':False,
            'scope':'All 25 cases: frozen window decisions, sample identity, per-run/split confusion matrices and ratios; not live latency',
            'completed_at_utc':datetime.now(timezone.utc).isoformat(),'auditor_sha256':sha(Path(__file__))}


if __name__=='__main__':
    report=HERE/'review/20261202/window-gate.json'
    write_report(report,{'passed':False,'status':'running'})
    try:result=evaluate()
    except BaseException as err:
        write_report(report,{'passed':False,'status':'failed','error':str(err)});raise
    write_report(report,result)
    print(json.dumps({k:v for k,v in result.items() if k!='cases'}))
