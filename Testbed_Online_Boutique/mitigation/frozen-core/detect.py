"""Reproducible offline rule baseline. Prediction functions never receive labels."""
import argparse
from collections import Counter
import csv
import gzip
import hashlib
import itertools
import json
import math
from pathlib import Path, PurePosixPath

import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent
LAB = HERE.parent
DATA = LAB / 'derived/gd5-prep-v1'
OUT = HERE / 'results/v1'
NS = 10**9
SHELLS = {'sh','bash','dash','ash','zsh','ksh'}
TOOLS = {'curl','wget','nmap','nc','netcat','socat','telnet'}


def need(ok,msg):
    if not ok: raise ValueError(msg)


def read(p): return json.loads(p.read_text(encoding='utf-8-sig'))


def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024**2),b''): h.update(b)
    return h.hexdigest()


def save(p,obj):
    p.parent.mkdir(parents=True,exist_ok=True)
    need(not p.exists(),'Immutable output exists: '+str(p))
    p.write_text(json.dumps(obj,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+'\n',encoding='utf-8')


def code_hashes(): return {p.name:sha(p) for p in (HERE/'detect.py',HERE/'protocol.json')}


def pairs(data,case):
    rid=case['run_id']
    with gzip.open(data/f'canonical/{rid}.ndjson.gz','rt',encoding='utf-8') as ef,gzip.open(data/f'ground-truth/events/{rid}.ndjson.gz','rt',encoding='utf-8') as gf:
        for x,y in itertools.zip_longest(ef,gf):
            need(x is not None and y is not None,'Event/GT length mismatch')
            e,g=json.loads(x),json.loads(y)
            need((e['normalized_line'],e['raw_file'],e['raw_line'])==(g['normalized_line'],g['raw_file'],g['raw_line']),'Event/GT alignment')
            yield e,g


def fit():
    need(read(LAB/'data-prep/published/strict-audit.json')['passed'],'Strict audit required')
    need(read(DATA/'dataset-manifest.json')['status']=='prepared','Prepared data required')
    protocol=read(HERE/'protocol.json')
    registry=read(DATA/'run-registry.json')
    inputs={}
    bins=set()
    training=[c for c in registry if c['split']=='train']
    for c in training:
        for folder in ('canonical','ground-truth/events'):
            p=DATA/f'{folder}/{c["run_id"]}.ndjson.gz';inputs[p.relative_to(DATA).as_posix()]=sha(p)
        report=read(DATA/f'reports/runs/{c["run_id"]}.json')
        for e,g in pairs(DATA,c):
            if report['evaluation_start_ns']<=e['timestamp_ns']<report['evaluation_end_ns'] and g['label']=='normal' and e['event_type']=='process_exec' and e['binary']:
                bins.add(e['binary'])
    stats_path=DATA/'baseline/train-normal-statistics.json'
    stats=read(stats_path)
    train_ids={c['run_id'] for c in training}
    for v in stats.values():need(set(v['fit_run_ids'])==train_ids and v['fit_label']=='normal','Invalid train statistics')
    with (LAB/'experiments/expected-communications.csv').open(encoding='utf-8') as f:
        edges=sorted({(r['source'],r['destination']) for r in csv.DictReader(f) if r['deployed']=='True'})
    candidates=[]
    for cfg in protocol['configs']:
        for statistic in protocol['statistics']:
            for multiplier in protocol['multipliers']:
                thresholds={f:max(float(stats[cfg]['features'][f][statistic]),1.0)*multiplier for f in protocol['features']}
                candidates.append({'candidate_id':f'{cfg}-{statistic}-x{multiplier:g}','config':cfg,'statistic':statistic,'multiplier':multiplier,'thresholds':thresholds})
    save(OUT/'fitted.json',{'protocol':protocol,'code':code_hashes(),'train_run_ids':sorted(train_ids),'observed_train_exec_binaries':sorted(bins),
         'allowed_edges':edges,'candidates':candidates,'input_hashes':inputs,'train_statistics_sha256':sha(stats_path),'dataset_manifest_sha256':sha(DATA/'dataset-manifest.json'),
         'note':'Observed exec baseline is incomplete for processes already running before capture; not PROCATCH reproduction'})
    print('Fitted from eight train runs; no validation/test prediction evaluated',flush=True)


def event_rules(e,model):
    """Observed fields only: no run/scenario/phase/actor/receipt/label inputs."""
    rules=[]
    if e['event_type']=='process_exec':
        binary=e.get('binary')
        base=PurePosixPath(binary or '').name
        if base in SHELLS:rules.append('shell_exec')
        if base in TOOLS:rules.append('network_tool_exec')
        if binary and binary not in model['observed_train_exec_binaries']:rules.append('unseen_exec_binary')
    if e['event_type']=='file_read_permission' and e.get('file_path'):
        rules.append('sensitive_file_permission')
    if e['event_type'] in ('tcp_connect_attempt','tcp_send'):
        source,dest=e.get('source_service_role'),e.get('destination_service')
        if source and dest and (source,dest) not in {tuple(x) for x in model['allowed_edges']}:
            rules.append('declared_service_edge')
    return rules


def window_rules(row,candidate):
    fired=[]
    for name,threshold in candidate['thresholds'].items():
        value=row.get(name)
        if value is not None and math.isfinite(value) and value>threshold:
            fired.append(name)
    return fired


def metric(counts):
    tp,fp,tn,fn=(counts[k] for k in ('tp','fp','tn','fn'))
    return {**dict(counts),'tp':tp,'fp':fp,'tn':tn,'fn':fn,
            'precision':tp/(tp+fp) if tp+fp else None,'recall':tp/(tp+fn) if tp+fn else None,
            'fpr':fp/(fp+tn) if fp+tn else None,'f1':2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else None}


def score(counts,label,predicted):
    counts['total']+=1
    if label=='unknown':
        counts['unknown']+=1;counts['unknown_alerts']+=bool(predicted)
    elif label=='attack':counts['tp' if predicted else 'fn']+=1
    elif label=='normal':counts['fp' if predicted else 'tn']+=1
    else:raise ValueError('Unsupported label')


def window_data(data,cfg,c):
    stem=f'{cfg}/{c["split"]}/{c["run_id"]}.parquet'
    gt=iter(pq.read_table(data/'ground-truth/windows'/stem).to_pylist())
    for batch in pq.ParquetFile(data/'windows'/stem).iter_batches():
        for row in batch.to_pylist():
            truth=next(gt)
            need(row['sample_id']==truth['sample_id'],'Window alignment')
            yield row,truth
    need(next(gt,None) is None,'Extra labels')


def event_evaluate(data,cases,model,tag):
    total=Counter();per_rule={};reports=[];evidence={}
    alerts=OUT/f'{tag}-event-alerts.ndjson.gz'
    need(not alerts.exists(),'Event alert output exists')
    with gzip.open(alerts,'wt',encoding='utf-8') as out:
        for c in cases:
            rid=c['run_id'];rp=read(data/f'reports/runs/{rid}.json')
            counts=Counter();hits=Counter();first_attack=None;first_match=None;unattributed=0
            for e,g in pairs(data,c):
                if not rp['evaluation_start_ns']<=e['timestamp_ns']<rp['evaluation_end_ns']:continue
                # Detector sees an explicit allowlist, never the ground truth or script identifiers.
                observed={k:e.get(k) for k in ('event_type','binary','file_path','source_service_role','destination_service')}
                fired=event_rules(observed,model)
                score(counts,g['label'],bool(fired))
                if e.get('destination_service') and not e.get('source_service_role'):unattributed+=1
                if g['label']=='attack':
                    first_attack=min(first_attack or e['timestamp_ns'],e['timestamp_ns'])
                    if fired:first_match=min(first_match or e['timestamp_ns'],e['timestamp_ns'])
                for rule in model['protocol']['event_rules']:
                    rc=per_rule.setdefault(rule,Counter());score(rc,g['label'],rule in fired)
                if fired:
                    hits.update(fired)
                    out.write(json.dumps({'run_id':rid,'pod_uid':e['pod_uid'],'timestamp_ns':e['timestamp_ns'],'rules':fired,'raw_file':e['raw_file'],'raw_line':e['raw_line']})+'\n')
            reports.append({'run_id':rid,'family':c['family'],'variant':c['variant'],'metrics':metric(counts),'rules':dict(hits),
                'attack_run_detected':bool(counts['tp']) if first_attack is not None else None,
                'event_time_offset_seconds':(first_match-first_attack)/NS if first_match is not None else None,
                'unknown_role_service_events_abstained':unattributed})
            total.update(counts);evidence[rid]=first_attack
            print(tag+' event replay '+rid,flush=True)
    return {'unit':'kernel event; no alert deduplication','overall':metric(total),'per_rule':{k:metric(v) for k,v in per_rule.items()},'runs':reports,
            'latency':'Offline event-time offset only; live ingestion and alert latency not measured'},evidence


def evaluate_windows(data,cases,candidate,first_attacks,emit=None):
    all_counts=Counter();runs=[]
    for c in cases:
        count=Counter();first=None
        for row,g in window_data(data,candidate['config'],c):
            fired=window_rules({k:row[k] for k in candidate['thresholds']},candidate)
            score(count,g['label'],bool(fired))
            if fired and g['label']=='attack':first=min(first or row['end_ns'],row['end_ns'])
            if fired and emit is not None:emit.write(json.dumps({'sample_id':row['sample_id'],'run_id':c['run_id'],'pod_uid':row['pod_uid'],'end_ns':row['end_ns'],'rules':fired})+'\n')
        start=first_attacks.get(c['run_id'])
        runs.append({'run_id':c['run_id'],'family':c['family'],'variant':c['variant'],'metrics':metric(count),
              'attack_run_detected':bool(count['tp']) if start is not None else None,
              'event_time_offset_seconds':(first-start)/NS if first is not None and start is not None else None})
        all_counts.update(count)
    eligible=[r for r in runs if r['attack_run_detected'] is not None]
    offsets=[r['event_time_offset_seconds'] for r in eligible if r['event_time_offset_seconds'] is not None]
    return {'candidate':candidate,'overall':metric(all_counts),'runs':runs,
            'attack_run_detection_fraction':sum(r['attack_run_detected'] for r in eligible)/len(eligible) if eligible else None,
            'mean_detected_event_time_offset_seconds':sum(offsets)/len(offsets) if offsets else None,
            'unit':'event-bearing Pod windows; overlapping rows are dependent; no population FPR or live latency claim'}


def select():
    model=read(OUT/'fitted.json');need(model['code']==code_hashes(),'Code changed after fit')
    cases=[c for c in read(DATA/'run-registry.json') if c['split']=='validation']
    events,first=event_evaluate(DATA,cases,model,'validation')
    save(OUT/'validation-events.json',events)
    candidates=[]
    for candidate in model['candidates']:
        result=evaluate_windows(DATA,cases,candidate,first)
        candidates.append(result)
    budget=model['protocol']['validation_normal_window_fpr_budget']
    eligible=[r for r in candidates if r['overall']['fpr'] is not None and r['overall']['fpr']<=budget]
    def key(r):
        recall=r['attack_run_detection_fraction'] or 0
        fpr=r['overall']['fpr'] if r['overall']['fpr'] is not None else 1
        delay=r['mean_detected_event_time_offset_seconds']
        step=10 if r['candidate']['config']=='T10' else 1
        return (-recall,fpr,delay if delay is not None else float('inf'),-step,r['candidate']['candidate_id'])
    chosen=min(eligible,key=key) if eligible else min(candidates,key=lambda r:(r['overall']['fpr'] if r['overall']['fpr'] is not None else 1,key(r)))
    save(OUT/'validation-candidates.json',candidates)
    save(OUT/'locked.json',{'candidate':chosen['candidate'],'fpr_budget_met':bool(eligible),'selection_split':'validation','selected_validation_result':chosen,
                           'fitted_sha256':sha(OUT/'fitted.json'),'code':code_hashes(),'test_evaluated_during_selection':False})
    print('Locked '+chosen['candidate']['candidate_id']+' before any test detector scores',flush=True)


def test():
    lock=read(OUT/'locked.json');need(lock['code']==code_hashes(),'Code changed after lock')
    need(lock['fitted_sha256']==sha(OUT/'fitted.json'),'Model changed after lock')
    need(not (OUT/'test-events.json').exists(),'Test already evaluated; do not retune/re-evaluate silently')
    model=read(OUT/'fitted.json')
    cases=[c for c in read(DATA/'run-registry.json') if c['split']=='test']
    events,first=event_evaluate(DATA,cases,model,'test')
    save(OUT/'test-events.json',events)
    with gzip.open(OUT/'test-window-alerts.ndjson.gz','wt',encoding='utf-8') as f:
        windows=evaluate_windows(DATA,cases,lock['candidate'],first,f)
    save(OUT/'test-windows.json',windows)
    auxiliary=LAB/'derived/gd5-admin-known-20261130'
    aux_cases=read(auxiliary/'run-registry.json')
    aux_events,aux_first=event_evaluate(auxiliary,aux_cases,model,'auxiliary-known-admin')
    save(OUT/'auxiliary-events.json',aux_events)
    save(OUT/'auxiliary-windows.json',evaluate_windows(auxiliary,aux_cases,lock['candidate'],aux_first))
    save(OUT/'evaluation-manifest.json',{'status':'evaluated_once_with_locked_configuration','locked_sha256':sha(OUT/'locked.json'),
         'test_runs':[c['run_id'] for c in cases],'test_tuned':False,'live_deployed':False,'code':code_hashes(),
         'limitations':model['protocol']['limitations'],'scores':{'event':events['overall'],'window':windows['overall']}})
    print(json.dumps(read(OUT/'evaluation-manifest.json')),flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('command',choices=['fit','select','test'])
    args=p.parse_args()
    {'fit':fit,'select':select,'test':test}[args.command]()
