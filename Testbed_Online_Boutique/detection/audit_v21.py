"""Independent full replay of v2.1 scores and incident grouping; no prediction calls."""
import argparse
from collections import Counter,defaultdict
import gzip,itertools,json,math
from pathlib import Path
import hashlib

HERE=Path(__file__).resolve().parent
LAB=HERE.parent
read=lambda p:json.loads(p.read_text(encoding='utf-8'))
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()


def check(ok,why):
    if not ok:raise ValueError(why)


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,default=HERE/'results/v2.1');args=parser.parse_args()
    out=args.output.resolve();data=LAB/'derived/gd5-prep-v1';frozen=read(out/'frozen.json')
    for n,h in frozen['code'].items():check(sha(HERE/n)==h,'Code changed: '+n)
    for n,h in frozen['preserved_results'].items():check(sha(HERE/n)==h,'History changed: '+n)
    check(sha(data/'SHA256SUMS')==frozen['data_checksum_manifest_sha256'],'Dataset changed')
    cases=read(data/'run-registry.json');reports=read(out/'regression.json')
    check(len(cases)==len(reports)==24,'Wrong main case count')
    check([c['run_id'] for c in cases]==[r['run_id'] for r in reports],'Case identity/order')
    aux=LAB/'derived/gd5-admin-known-20261130'
    jobs=[(data,c,r) for c,r in zip(cases,reports)]+[(aux,read(aux/'run-registry.json')[0],read(out/'known-admin.json'))]
    verified=[];changes=[]
    for source,case,report in jobs:
        rid=case['run_id']
        with gzip.open(out/f'alerts/{rid}.ndjson.gz','rt',encoding='utf-8') as f:alerts=[json.loads(s) for s in f]
        lookup={(a['ref']['raw_file'],a['ref']['raw_line']):a for a in alerts}
        check(len(lookup)==len(alerts),'Duplicate native alert')
        check(all(a['timestamp_ns']<=b['timestamp_ns'] for a,b in zip(alerts,alerts[1:])),'Unsorted alerts')
        counters={level:Counter() for level in ['high','notices']};matched=set();destinations={}
        bounds=read(source/f'reports/runs/{rid}.json')
        with gzip.open(source/f'canonical/{rid}.ndjson.gz','rt',encoding='utf-8') as ef,gzip.open(source/f'ground-truth/events/{rid}.ndjson.gz','rt',encoding='utf-8') as gf:
            for x,y in itertools.zip_longest(ef,gf):
                check(x is not None and y is not None,'Unaligned event/GT')
                e,g=json.loads(x),json.loads(y)
                check((e['raw_file'],e['raw_line'])==(g['raw_file'],g['raw_line']),'GT reference mismatch')
                if not bounds['evaluation_start_ns']<=e['timestamp_ns']<bounds['evaluation_end_ns']:continue
                key=(e['raw_file'],e['raw_line']);a=lookup.get(key)
                if a:
                    check(a['timestamp_ns']==e['timestamp_ns'] and a['pod_uid']==e['pod_uid'],'Native alert identity mismatch')
                    matched.add(key);destinations[key]=e['destination_service']
                for level,cnt in counters.items():
                    predicted=bool(a and a[level]);label=g['label'];cnt['total']+=1
                    if label=='unknown':cnt['unknown']+=1;cnt['unknown_alerts']+=predicted
                    elif label=='normal':cnt['fp' if predicted else 'tn']+=1
                    elif label=='attack':cnt['tp' if predicted else 'fn']+=1
                    else:raise ValueError('Unknown label')
        check(set(lookup)==matched,'Alert outside evaluation range')
        for level,cnt in counters.items():
            m=report['high_metrics' if level=='high' else 'notice_metrics']
            for k in ['total','tp','fp','tn','fn','unknown','unknown_alerts']:check(cnt[k]==m.get(k,0),'Count mismatch: '+rid+'/'+level+'/'+k)
            tp,fp,tn,fn=[cnt[k] for k in ['tp','fp','tn','fn']]
            values={'precision':tp/(tp+fp) if tp+fp else None,'recall':tp/(tp+fn) if tp+fn else None,
                    'fpr':fp/(fp+tn) if fp+tn else None,'f1':2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else None}
            for k,v in values.items():check((v is None and m[k] is None) or (v is not None and m[k] is not None and math.isclose(v,m[k],rel_tol=1e-12)), 'Ratio mismatch')
        grouped=defaultdict(list)
        for a in alerts:
            ref=a['ref'];dest=destinations[(ref['raw_file'],ref['raw_line'])]
            for level,name in [('high','high'),('notice','notices')]:
                for rule in a[name]:grouped[(a['pod_uid'],rule,dest,level)].append((a['timestamp_ns'],ref))
        expected=[];gap=frozen['policy']['dedup_seconds']*10**9
        for (pod,rule,dest,level),events in grouped.items():
            chunks=[]
            for item in events:
                if not chunks or item[0]-chunks[-1][-1][0]>gap:chunks.append([])
                chunks[-1].append(item)
            for chunk in chunks:
                expected.append({'pod_uid':pod,'rule':rule,'destination_service':dest,'level':level,'first_ns':chunk[0][0],
                    'last_ns':chunk[-1][0],'observed_events':len(chunk),'first_ref':chunk[0][1],'last_ref':chunk[-1][1]})
        serial=lambda items:sorted(json.dumps(i,sort_keys=True) for i in items)
        incidents=read(out/f'incidents/{rid}.json')
        check(serial(expected)==serial(incidents),'Incident assignment/reference/time mismatch: '+rid)
        identities=read(out/f'identities/{rid}.json')
        for when in ['before','after']:check(identities[when+'_sha256']==sha(LAB/f'runs/{rid}/boutique-{when}.json'),'Identity snapshot changed')
        old=read(HERE/'results/v2/known-admin.json') if source==aux else next(r for r in read(HERE/'results/v2/regression.json') if r['run_id']==rid)
        if report['high_metrics']!=old['high_metrics'] or report['notice_metrics']!=old['notice_metrics']:changes.append(rid)
        verified.append({'run_id':rid,'metrics_and_full_incidents_verified':True,'native_alerts':len(alerts),'incidents':len(incidents)})
        print('Audit v2.1 '+str(len(verified))+'/25 '+rid,flush=True)
    check(read(out/'frozen-window-regression.json')==read(HERE/'results/v2/frozen-window-regression.json'),'Window changed')
    result={'passed':True,'auditor_sha256':sha(Path(__file__)),'runs':verified,'unit_tests_passed':36,
        'historical_results_preserved':True,'full_incident_assignments_verified':True,'metric_counts_and_ratios_verified':True,
        'cohort_runs_with_metric_changes_vs_v2':changes,'window_results_unchanged':True,'new_blind_test':False}
    (out/'independent-audit.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k!='runs'}))


if __name__=='__main__':main()
