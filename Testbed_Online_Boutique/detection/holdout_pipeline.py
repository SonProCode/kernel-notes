"""Prepare/evaluate the preregistered new cohort without modifying v2.1.

All new rows are evaluation-only. No calls to fit/select/training_baseline.
"""
import argparse,copy,gzip,json,sys,time
from collections import Counter
from pathlib import Path
import yaml

HERE=Path(__file__).resolve().parent
LAB=HERE.parent
FOLDER=HERE/'holdout-20261203'
DEFAULT_DATA=LAB/'derived/gd5-holdout-20261203'
sys.path.insert(0,str(LAB/'data-prep'))
import prepare as prep
import harden_v21 as detector
from semantic_reference import validate_policy,require
from semantic_release_gate import read,sha,write_report,verify_sums


def freeze_check():
    plan=read(LAB/'experiments/repeat-protocol-v3.json')
    require(sha(FOLDER/'frozen.json')==plan['detector_freeze']['sha256'],'Baseline manifest differs from preregistered protocol')
    require(sha(LAB/'experiments/repeat-protocol-v3.json')==read(FOLDER/'launch.json')['protocol_sha256'],'Acquisition protocol differs from launch checkpoint')
    frozen=read(FOLDER/'frozen.json')
    for name,digest in frozen['files_sha256'].items():
        require(sha(LAB/name)==digest,'Frozen baseline changed: '+name)
    require(frozen['fit_allowed'] is False and frozen['retuning_allowed'] is False,'Evaluation contract changed')
    return frozen


def checked_cases(batch):
    state=read(batch/'batch.json');review=read(batch/'cohort-review.json');plan=read(batch/'protocol.json')
    require(state['status']=='completed' and review['passed'],'Acquisition/evidence review has not passed')
    require(not state.get('final_environment_errors') and not state.get('final_environment_error'),'Final environment did not pass')
    require(sha(batch/'protocol.json')==sha(LAB/'experiments/repeat-protocol-v3.json')==state['protocol_sha256'],'Preregistered acquisition protocol changed')
    require(sha(batch/'coordinator.py')==state['coordinator_sha256']==plan['source_sha256']['repeat_batch.py'],'Coordinator changed')
    require(len(state['cases'])==len(plan['cases'])==len(review['cases'])==24,'Wrong new cohort size')
    require([c['case_id'] for c in state['cases']]==[c['case_id'] for c in plan['cases']],'Schedule differs')
    require(all(c.get('passed') for c in review['cases']) and len(review['pairs'])==6 and all(c['passed'] for c in review['pairs']),'Evidence/pair gate failed')
    require([(c['case_id'],c['run_id']) for c in review['cases']]==[(c['case_id'],c['run_id']) for c in state['cases']],'Evidence review belongs to different cases')
    require({(p['round'],p['family']) for p in review['pairs']}=={(r,f) for r in [1,2,3] for f in ['S4','S5']},'Missing/duplicate control pair')
    for pair in review['pairs']:
        for variant,key in [('control','control_run'),('action','intervention_run')]:
            case=next(c for c in state['cases'] if c['round']==pair['round'] and c['family']==pair['family'] and c['variant']==variant)
            require(pair[key]==case['run_id'],'Pair references a different run')
    cases=[]
    for case,expected in zip(state['cases'],plan['cases']):
        require(case['status']=='completed' and not case.get('carried_forward'),'Old/failed case cannot enter new cohort')
        require(all(case[k]==expected[k] for k in ['case_id','round','family','variant','actor_node','args']),'Case configuration changed')
        run=LAB/'runs'/case['run_id']
        require(run.resolve().parent==(LAB/'runs').resolve(),'Run path escaped')
        require(sha(run/'dataset.tar.gz')==case['archive'],'Archive differs from recorded acquisition')
        cases.append({**{k:case[k] for k in ['case_id','round','family','variant','actor_node','run_id']},
                      'split':'holdout','source_batch':batch.name,'carried_forward':False,'archive_sha256':case['archive']})
    require(len({c['run_id'] for c in cases})==24,'Duplicate new run')
    return cases


def seal(root):
    files=sorted(p for p in root.rglob('*') if p.is_file() and p!=root/'SHA256SUMS')
    (root/'SHA256SUMS').write_text(''.join(sha(p)+'  '+p.relative_to(root).as_posix()+'\n' for p in files),encoding='utf-8')


def prepare_dataset(batch,out):
    freeze_check();cases=checked_cases(batch)
    require(not out.exists(),'Use a new preparation output path; do not overwrite history')
    out.mkdir(parents=True);start=time.perf_counter()
    protocol=yaml.safe_load((LAB/'data-prep/preparation-protocol.yaml').read_text(encoding='utf-8'))
    protocol.update(protocol_id='gd5-temporal-holdout-prep-20261203-v1',qa_seed=20261203,split_by_round={1:'holdout',2:'holdout',3:'holdout'})
    for key in ['expected_events','expected_labels','auxiliary_admin_run']:protocol.pop(key,None)
    inputs={}
    for root in [batch,*[LAB/'runs'/c['run_id'] for c in cases]]:
        for path in root.iterdir():
            if path.is_file():inputs[path.relative_to(LAB).as_posix()]=sha(path)
    matrix=LAB/'experiments/expected-communications.csv';inputs[matrix.relative_to(LAB).as_posix()]=sha(matrix)
    prep.write_json(out/'run-registry.json',cases);prep.write_json(out/'input-checksums.json',inputs)
    prep.write_json(out/'feature-allowlist.json',{'primary':list(prep.FEATURES),'metadata':['sample_id','run_id','pod_uid','start_ns','end_ns'],'exploratory_excluded_from_primary':list(prep.EXPLORATORY)})
    prep.write_json(out/'pipeline-provenance.json',{'batch':batch.name,'protocol':protocol,'builder_code':prep.source_hash(),
                    'wrapper_sha256':sha(Path(__file__)),'frozen_manifest_sha256':sha(FOLDER/'frozen.json'),
                    'all_rows_evaluation_only':True,'training_baseline_computed':False,'thresholds_chosen':False})
    memory=prep.Memory(protocol['peak_rss_limit_mib']);reports=[]
    for i,case in enumerate(cases,1):
        print(f'Prepare new cohort {i}/24 {case["run_id"]}',flush=True)
        report=prep.process_run(case,out,protocol,memory)
        require(not report['raw_only_events'],'Unselected raw events need review before scoring')
        reports.append(report)
    totals=Counter();labels=Counter()
    for r in reports:totals.update(r['events']);labels.update(r['labels'])
    for name,digest in inputs.items():require(sha(LAB/name)==digest,'Acquisition input changed during preparation')
    freeze_check()
    prep.write_json(out/'reports/quality-report.json',{'passed':True,'full_cohort':True,'original_inputs_unchanged':True,
                    'run_count':24,'events':dict(totals),'labels':dict(labels),'independent_feature_audit_still_required':True,
                    'fit_performed':False,'rss_peak_sampled_mib':round(memory.peak/1024**2,2),'elapsed_seconds':round(time.perf_counter()-start,2)})
    prep.write_json(out/'dataset-manifest.json',{'status':'prepared_pending_independent_audit','batch':batch.name,'run_count':24,
                    'event_count':sum(totals.values()),'labels':dict(labels),'all_rows_evaluation_only':True,'fit_performed':False,
                    'window_counts':{cfg:sum(r['windows'][cfg]['rows'] for r in reports) for cfg in protocol['windows']}})
    seal(out);print(json.dumps(read(out/'dataset-manifest.json')),flush=True)


def aggregate_metrics(reports,key):
    count=Counter()
    for r in reports:
        for name in ['total','tp','fp','tn','fn','unknown','unknown_alerts']:count[name]+=r[key].get(name,0)
    return detector.base.v1.metric(count)


def evaluate_dataset(data,out):
    freeze_check();verify_sums(data)
    gate=read(FOLDER/'data-audit.json')
    require(gate['passed'] and gate['data_checksum_manifest_sha256']==sha(data/'SHA256SUMS'),'Independent data audit required for these exact inputs')
    require(gate['auditor_sha256']==sha(HERE/'holdout_data_audit.py'),'Data audit implementation changed since verification')
    require(not out.exists(),'Use a new evaluation output path; first result must remain')
    cases=read(data/'run-registry.json')
    require(len(cases)==24 and all(c['split']=='holdout' for c in cases),'Only all 24 new holdout runs are allowed')
    old_ids={r['run_id'] for r in read(LAB/'derived/gd5-prep-v1/run-registry.json')}
    require(not old_ids & {c['run_id'] for c in cases},'Old development run in new cohort')
    out.mkdir(parents=True)
    policy=detector.policy();validate_policy(policy)
    require(policy==read(HERE/'results/v2.1/policy.json'),'Baseline policy changed')
    model=read(HERE/'results/v1/fitted.json');candidate=read(HERE/'results/v1/locked.json')['candidate']
    require(candidate['candidate_id']=='R5-max-x1','Locked window candidate changed')
    for name in ['alerts','identities','incidents']:(out/name).mkdir()
    prep.write_json(out/'policy.json',policy);prep.write_json(out/'candidate.json',candidate)
    prep.write_json(out/'provenance.json',{'baseline_manifest_sha256':sha(FOLDER/'frozen.json'),'data_checksum_manifest_sha256':sha(data/'SHA256SUMS'),
                    'runner_sha256':sha(Path(__file__)),'data_audit_sha256':sha(FOLDER/'data-audit.json'),'evaluation_class':'fresh temporal acquisition of known scenario families',
                    'fit_performed':False,'thresholds_retuned':False})
    # Use the exact frozen replay and predictor. Only input/output paths differ.
    detector.base.Engine=detector.Engine;detector.base.Incidents=detector.Incidents;detector.base.ns=detector.timestamp_ns
    reports=[]
    for i,case in enumerate(cases,1):
        report=detector.base.replay(data,case,policy,model,out)
        report['evaluation_class']='fresh temporal acquisition; same lab and known scenario families'
        reports.append(report);print(f'Evaluate frozen v2.1 {i}/24 {case["run_id"]}',flush=True)
    prep.write_json(out/'events.json',reports)
    first={r['run_id']:r['first_attack_ns'] for r in reports}
    with gzip.open(out/'window-alerts.ndjson.gz','wt',encoding='utf-8') as f:
        windows=detector.base.v1.evaluate_windows(data,cases,candidate,first,f)
    prep.write_json(out/'windows.json',windows)
    per_run=[]
    for event,window in zip(reports,windows['runs']):
        require(event['run_id']==window['run_id'],'Run alignment')
        attack=event['first_attack_ns'] is not None
        per_run.append({'run_id':event['run_id'],'family':event['family'],'variant':event['variant'],
                        'attack_present':attack,'native_high_tp':event['high_metrics']['tp'],'window_tp':window['metrics']['tp'],
                        'combined_attack_run_hit':bool(event['high_metrics']['tp'] or window['metrics']['tp']) if attack else None})
    eligible=[r for r in per_run if r['attack_present']]
    summary={'status':'evaluated_pending_independent_audit','evaluation_class':'new temporal acquisition of known scenarios; not novel-attack generalization',
             'cases':24,'high_events':aggregate_metrics(reports,'high_metrics'),'notice_events':aggregate_metrics(reports,'notice_metrics'),
             'r5_windows':windows['overall'],'attack_runs_hit':sum(r['combined_attack_run_hit'] for r in eligible),'attack_runs_total':len(eligible),
             'per_run':per_run,'fit_performed':False,'thresholds_retuned':False,'live_latency_measured':False,
             'by_family_variant':{family+'/'+variant:{'high_events':aggregate_metrics([r for r in reports if r['family']==family and r['variant']==variant],'high_metrics'),
                  'notice_events':aggregate_metrics([r for r in reports if r['family']==family and r['variant']==variant],'notice_metrics')}
                  for family,variant in sorted({(r['family'],r['variant']) for r in reports})}}
    freeze_check();prep.write_json(out/'summary.json',summary);seal(out)
    print(json.dumps({k:v for k,v in summary.items() if k not in ['per_run','by_family_variant']}),flush=True)


def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('command',choices=['prepare','evaluate','verify-freeze'])
    ap.add_argument('--batch',type=Path);ap.add_argument('--dataset',type=Path,default=DEFAULT_DATA)
    ap.add_argument('--output',type=Path,default=FOLDER/'results-v21')
    args=ap.parse_args()
    if args.command=='verify-freeze':freeze_check();print('Frozen baseline verified; no fitting allowed')
    elif args.command=='prepare':
        require(args.batch is not None,'--batch required');prepare_dataset(args.batch.resolve(),args.dataset.resolve())
    else:evaluate_dataset(args.dataset.resolve(),args.output.resolve())


if __name__=='__main__':main()
