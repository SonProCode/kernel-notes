"""Independently verify new-cohort reasons, metrics, incidents and R5 alerts.

Imports no production predictor. Reference decisions receive observations only.
"""
import argparse,gzip,itertools,json,math
from collections import Counter,defaultdict
from pathlib import Path
import pyarrow.parquet as pq
from semantic_reference import Reference,compare_record,require
from semantic_release_gate import FIELDS,context,read,sha,write_report,verify_sums
from audit_frozen_windows import check_metrics

HERE=Path(__file__).resolve().parent;LAB=HERE.parent;FOLDER=HERE/'holdout-20261203'


def score(counts,label,pred):
    counts['total']+=1
    if label=='unknown':counts['unknown']+=1;counts['unknown_alerts']+=int(pred)
    elif label in ['normal','attack']:counts[('fp' if pred else 'tn') if label=='normal' else ('tp' if pred else 'fn')]+=1
    else:raise ValueError('Unsupported label')


def native(data,case,out,report,policy,model):
    rid=case['run_id'];run=LAB/'runs'/rid;identities,roles,mapping,nodes=context(run)
    saved=read(out/f'identities/{rid}.json');require(saved['identities']==identities,'Identity map differs')
    for when in ['before','after']:require(saved[when+'_sha256']==sha(run/f'boutique-{when}.json'),'Identity source changed')
    bounds=read(data/f'reports/runs/{rid}.json');items=[]
    with gzip.open(data/f'canonical/{rid}.ndjson.gz','rt',encoding='utf-8') as ef,gzip.open(data/f'ground-truth/events/{rid}.ndjson.gz','rt',encoding='utf-8') as gf:
        for x,y in itertools.zip_longest(ef,gf):
            require(x is not None and y is not None,'Event/GT length mismatch');e,g=json.loads(x),json.loads(y)
            require((e['normalized_line'],e['raw_file'],e['raw_line'])==(g['normalized_line'],g['raw_file'],g['raw_line']),'Native GT identity mismatch')
            require(e['source_service_role']==roles.get(e['pod_uid']),'Source role differs')
            if e['event_type'] in ['tcp_connect_attempt','tcp_send']:
                sock=e['socket'] or {};address=sock.get('dst_ip');port=sock.get('dst_port');targets=mapping.get((address,port),set())
                service=next(iter(targets)) if len(targets)==1 else None
                cls='unresolved' if not address or not isinstance(port,int) or len(targets)>1 else 'service' if service else 'node' if address in nodes else 'other'
                require((service,cls)==(e['destination_service'],e['destination_class']),'Destination mapping differs')
            items.append(({k:e.get(k) for k in FIELDS},g['label'],{'raw_file':e['raw_file'],'raw_line':e['raw_line']}))
    items.sort(key=lambda x:x[0]['timestamp_ns']);reference=Reference([e for e,g,r in items],policy,model,identities)
    with gzip.open(out/f'alerts/{rid}.ndjson.gz','rt',encoding='utf-8') as f:alerts=[json.loads(s) for s in f]
    key=lambda r:(r['raw_file'],r['raw_line'])
    actual={key(a['ref']):a for a in alerts};require(len(actual)==len(alerts),'Duplicate alert reference')
    counts={k:Counter() for k in ['high','notice']};covered=Counter();rules=Counter();matched=set();groups=defaultdict(list)
    first_attack=None;first_hit=None;verified=0
    for i,(e,label,ref) in enumerate(items):
        if not bounds['evaluation_start_ns']<=e['timestamp_ns']<bounds['evaluation_end_ns']:continue
        expected=reference.decision(i);a=actual.get(key(ref));compare_record(expected,a);high,notice,cov=expected;verified+=1
        if a:
            require(bool(a['high'] or a['notices']),'Empty persisted alarm')
            require(a['timestamp_ns']==e['timestamp_ns'] and a['pod_uid']==e['pod_uid'],'Alert metadata differs');matched.add(key(ref))
        score(counts['high'],label,bool(high));score(counts['notice'],label,bool(notice));rules.update(high)
        if cov:
            covered['protected_service_events']+=1;covered['identity_known' if cov['protected_service_identity_known'] else 'identity_unknown_abstained']+=1
        if label=='attack':
            first_attack=min(first_attack if first_attack is not None else e['timestamp_ns'],e['timestamp_ns'])
            if high:first_hit=min(first_hit if first_hit is not None else e['timestamp_ns'],e['timestamp_ns'])
        for level,tags in [('high',high),('notice',notice)]:
            for rule in tags:groups[(e['pod_uid'],rule,e.get('destination_service'),level)].append((e['timestamp_ns'],ref))
    require(matched==set(actual),'Unexplained persisted alert')
    for level,field in [('high','high_metrics'),('notice','notice_metrics')]:check_metrics(counts[level],report[field])
    require(dict(covered)==report['identity_coverage'] and dict(rules)==report['high_rule_event_matches'],'Coverage/rule summary differs')
    require(first_attack==report['first_attack_ns'],'First attack timestamp differs')
    offset=(first_hit-first_attack)/10**9 if first_hit is not None else None
    require(offset==report['offline_event_time_offset_seconds'],'Native offline offset differs')
    require(report['attack_run_high_detected']==(bool(counts['high']['tp']) if first_attack is not None else None),'Native run detection flag differs')
    expected_incidents=[]
    for (pod,rule,dest,level),events in groups.items():
        chunks=[]
        for item in events:
            if not chunks or item[0]-chunks[-1][-1][0]>policy['dedup_seconds']*10**9:chunks.append([])
            chunks[-1].append(item)
        for chunk in chunks:expected_incidents.append({'pod_uid':pod,'rule':rule,'destination_service':dest,'level':level,
             'first_ns':chunk[0][0],'last_ns':chunk[-1][0],'first_ref':chunk[0][1],'last_ref':chunk[-1][1],'observed_events':len(chunk)})
    actual_incidents=read(out/f'incidents/{rid}.json');serial=lambda a:sorted(json.dumps(x,sort_keys=True) for x in a)
    require(serial(expected_incidents)==serial(actual_incidents),'Incident grouping/time/reference differs')
    require(dict(Counter(x['level'] for x in actual_incidents))==report['incident_counts'],'Incident summary differs')
    return {'counts':counts,'decisions':verified,'first_attack':first_attack,'native_alerts':len(alerts),'incidents':len(actual_incidents)}


def windows(data,case,out,saved,candidate,first_attack,all_alerts):
    rid=case['run_id'];stem=f'R5/holdout/{rid}.parquet'
    features=pq.read_table(data/'windows'/stem).to_pylist();truth=pq.read_table(data/'ground-truth/windows'/stem).to_pylist()
    require(len(features)==len(truth),'Window GT length differs');counts=Counter();expected={};first_hit=None
    for e,g in zip(features,truth):
        require(e['sample_id']==g['sample_id'] and e['run_id']==rid,'Window GT/sample mismatch')
        tags=[k for k,v in candidate['thresholds'].items() if e[k] is not None and math.isfinite(e[k]) and e[k]>v]
        if tags:
            require(e['sample_id'] not in expected,'Duplicate window alert')
            expected[e['sample_id']]={'sample_id':e['sample_id'],'run_id':rid,'pod_uid':e['pod_uid'],'end_ns':e['end_ns'],'rules':tags}
            if g['label']=='attack':first_hit=min(first_hit if first_hit is not None else e['end_ns'],e['end_ns'])
        score(counts,g['label'],bool(tags))
    actual={a['sample_id']:a for a in all_alerts if a['run_id']==rid};require(actual==expected,'Window alert identities/reasons differ')
    check_metrics(counts,saved['metrics'])
    offset=(first_hit-first_attack)/10**9 if first_hit is not None and first_attack is not None else None
    require(offset==saved['event_time_offset_seconds'],'Window offline offset differs')
    require(saved['attack_run_detected']==(bool(counts['tp']) if first_attack is not None else None),'Window run detection flag differs')
    return counts,len(features)


def audit(data,out):
    def freeze_check():
        frozen=read(FOLDER/'frozen.json')
        plan=read(LAB/'experiments/repeat-protocol-v3.json')
        require(sha(FOLDER/'frozen.json')==plan['detector_freeze']['sha256'],'Preregistered freeze manifest changed')
        require(sha(LAB/'experiments/repeat-protocol-v3.json')==read(FOLDER/'launch.json')['protocol_sha256'],'Protocol differs from launch')
        require(frozen['fit_allowed'] is False and frozen['retuning_allowed'] is False,'Evaluation contract changed')
        for name,digest in frozen['files_sha256'].items():require(sha(LAB/name)==digest,'Baseline changed: '+name)
    freeze_check();verify_sums(data);verify_sums(out)
    provenance=read(out/'provenance.json')
    require(provenance['data_checksum_manifest_sha256']==sha(data/'SHA256SUMS'),'Evaluation input changed')
    require(provenance['baseline_manifest_sha256']==sha(FOLDER/'frozen.json'),'Evaluation baseline manifest changed')
    require(provenance['runner_sha256']==sha(HERE/'holdout_pipeline.py'),'Evaluation runner changed')
    require(provenance['data_audit_sha256']==sha(FOLDER/'data-audit.json'),'Evaluation data audit changed')
    cases=read(data/'run-registry.json');events=read(out/'events.json');window=read(out/'windows.json');summary=read(out/'summary.json')
    require(len(cases)==24 and len(events)==24 and len(window['runs'])==24 and len(summary['per_run'])==24 and summary['cases']==24,'Wrong cohort/output cardinality')
    require(len({c['run_id'] for c in cases})==24 and all(c['split']=='holdout' for c in cases),'Wrong registry identity/split')
    require(summary['fit_performed'] is False and summary['thresholds_retuned'] is False and summary['live_latency_measured'] is False,'Unsupported evaluation claim')
    require([c['run_id'] for c in cases]==[r['run_id'] for r in events]==[r['run_id'] for r in window['runs']],'Output order/case differs')
    policy=read(out/'policy.json');require(policy==read(HERE/'results/v2.1/policy.json'),'Policy changed')
    candidate=read(HERE/'results/v1/locked.json')['candidate'];require(read(out/'candidate.json')==window['candidate']==candidate,'Window candidate changed')
    model=read(HERE/'results/v1/fitted.json')
    with gzip.open(out/'window-alerts.ndjson.gz','rt',encoding='utf-8') as f:wa=[json.loads(s) for s in f]
    require(len({a['sample_id'] for a in wa})==len(wa) and {a['run_id'] for a in wa}<={c['run_id'] for c in cases},'Unknown/duplicate window alert')
    totals={k:Counter() for k in ['high','notice','window']};details=[];hits=0;eligible=0;family_counts=defaultdict(lambda:{k:Counter() for k in ['high','notice']})
    for case,er,wr,sr in zip(cases,events,window['runs'],summary['per_run']):
        require(er['family']==wr['family']==case['family'] and er['variant']==wr['variant']==case['variant'],'Run scenario metadata differs')
        result=native(data,case,out,er,policy,model);wc,nw=windows(data,case,out,wr,candidate,result['first_attack'],wa)
        attack=result['first_attack'] is not None;combined=bool(result['counts']['high']['tp'] or wc['tp']) if attack else None
        require(sr=={'run_id':case['run_id'],'family':case['family'],'variant':case['variant'],'attack_present':attack,
                     'native_high_tp':result['counts']['high']['tp'],'window_tp':wc['tp'],'combined_attack_run_hit':combined},'Combined run summary differs')
        eligible+=int(attack);hits+=int(bool(combined))
        for level in ['high','notice']:
            totals[level].update(result['counts'][level]);family_counts[case['family']+'/'+case['variant']][level].update(result['counts'][level])
        totals['window'].update(wc)
        details.append({'run_id':case['run_id'],'native_decisions':result['decisions'],'r5_windows':nw,'native_alerts':result['native_alerts'],'incidents':result['incidents']})
        print(f'Independent result audit {len(details)}/24 {case["run_id"]}',flush=True)
    require(hits==summary['attack_runs_hit'] and eligible==summary['attack_runs_total'],'Attack-run denominator/result differs')
    for level,key in [('high','high_events'),('notice','notice_events'),('window','r5_windows')]:check_metrics(totals[level],summary[key])
    check_metrics(totals['window'],window['overall'])
    eligible_windows=[r for r in window['runs'] if r['attack_run_detected'] is not None]
    fraction=sum(r['attack_run_detected'] for r in eligible_windows)/len(eligible_windows) if eligible_windows else None
    offsets=[r['event_time_offset_seconds'] for r in eligible_windows if r['event_time_offset_seconds'] is not None]
    mean=sum(offsets)/len(offsets) if offsets else None
    require(fraction==window['attack_run_detection_fraction'] and mean==window['mean_detected_event_time_offset_seconds'],'Window cohort detection/offset summary differs')
    require(set(summary['by_family_variant'])==set(family_counts),'Family summary keys differ')
    for name,count in family_counts.items():
        for level in ['high','notice']:check_metrics(count[level],summary['by_family_variant'][name][level+'_events'])
    freeze_check()
    return {'passed':True,'status':'complete','cases':details,'native_decisions_verified':sum(x['native_decisions'] for x in details),
            'r5_windows_verified':sum(x['r5_windows'] for x in details),'metadata_rebuilt_from_snapshots':True,
            'native_and_window_alert_reasons_verified':True,'full_incident_assignments_verified':True,'all_reported_confusion_matrices_verified':True,
            'offline_per_run_offsets_verified':True,'data_checksum_manifest_sha256':sha(data/'SHA256SUMS'),'result_checksum_manifest_sha256':sha(out/'SHA256SUMS'),
            'auditor_sha256':sha(Path(__file__)),'semantic_reference_sha256':sha(HERE/'semantic_reference.py'),
            'production_predictor_imported':False}


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--dataset',type=Path,default=LAB/'derived/gd5-holdout-20261203')
    ap.add_argument('--output',type=Path,default=FOLDER/'results-v21');args=ap.parse_args();report=FOLDER/'result-audit.json'
    write_report(report,{'passed':False,'status':'running'})
    try:result=audit(args.dataset.resolve(),args.output.resolve())
    except BaseException as err:write_report(report,{'passed':False,'status':'failed','error':str(err)});raise
    write_report(report,result);print(json.dumps({k:v for k,v in result.items() if k!='cases'}))
