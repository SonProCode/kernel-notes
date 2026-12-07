"""Read-only audit of GD6 pilot: native evidence, actual policy objects and client effects.

Uses the independent GD5 reference, never the production predictor. Does not
claim full live event recall or cryptographic/L7 authorization.
"""
import argparse,hashlib,ipaddress,json,sys,statistics
from pathlib import Path
HERE=Path(__file__).resolve().parent;LAB=HERE.parent
sys.path.insert(0,str(LAB/'detection'))
from semantic_reference import Reference,require
from semantic_release_gate import timestamp

def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def lines(p):return [json.loads(s) for s in p.read_text(encoding='utf-8').splitlines() if s.strip()]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def stream_objects(p):
    text=p.read_text(encoding='utf-8');decoder=json.JSONDecoder();out=[]
    while text.strip():
        obj,n=decoder.raw_decode(text.lstrip());out.append(obj);text=text.lstrip()[n:]
    return out

def audit(run):
    state=read(run/'status.json');plan=read(run/'protocol.json')
    require(state['status']=='completed' and not state['cleanup_errors'],'Run/cleanup did not pass')
    require(len(state['cases'])==len(plan['cases'])==9,'Exactly nine planned conditions required')
    require([x['id'] for x in state['cases']]==[x['id'] for x in plan['cases']],'Case support differs')
    require(read(run/'application-before.json')==read(run/'application-after.json'),'Application changed')
    if plan.get('cleanup_witness_required'):
        for name in ['cleanup-witness.json','wrapper-cleanup-witness.json']:
            require(read(run/name)['passed'],'Missing successful graceful cleanup witness')
        require(read(run/'cleanup-witness.json')['observed_ns']<=state['finished_ns'],'Run finished before cleanup was witnessed')
        require(sha(run/'source/frozen-core/model.json')==sha(LAB/'detection/results/v1/fitted.json'),'Archived fitted model differs from frozen model')
    require(sha(HERE/'frozen-core/model.json')==sha(LAB/'detection/results/v1/fitted.json'),'Original fitted model changed')
    for name,h in plan['sha256'].items():require(sha(run/'source'/name)==h,'Archived pilot implementation differs from protocol: '+name)
    policy=read(LAB/'detection/results/v2.1/policy.json');model=read(HERE/'frozen-core/model.json')
    context=read(run/'observer-service-context.json');payment=context['payment'];addresses={(ip,p['port']) for ip in payment['spec']['clusterIPs'] for p in payment['spec']['ports']}
    final=read(run/'observer-final-context.json')
    require(not final['networkpolicies']['items'] and final['loadgenerator']['spec']['replicas']==0,'Final policy/load state is not clean')
    require(not any(p['metadata'].get('labels',{}).get('experiment-run') for p in final['pods']['items']),'Experiment Pod remains')
    require(payment['metadata']['uid']==final['payment_service']['metadata']['uid'] and payment['spec']==final['payment_service']['spec'],'Payment Service changed during cohort')
    for node in final['nodes']['items']:
        cs={c['type']:c['status'] for c in node['status']['conditions']}
        require(cs.get('Ready')=='True' and not any(cs.get(x)=='True' for x in ['MemoryPressure','DiskPressure','PIDPressure']),'Final node unhealthy')
    for s in context['slices']['items']:
        for ep in s['endpoints']:
            for ip in ep['addresses']:
                for p in s['ports']:addresses.add((ip,p['port']))
    witness=stream_objects(run/'policy-watch.jsonstream')
    actual_policies={e['object']['metadata']['uid']:e['object'] for e in witness if e['type']=='ADDED'}
    deleted={e['object']['metadata']['uid'] for e in witness if e['type']=='DELETED'}
    normal=read(run/'approved-probe.json');require(normal['spec']['serviceAccountName']=='checkoutservice','Approved identity differs')
    static=run/'static-l4';static_policy=read(static/'policy.json');spuid=static_policy['metadata']['uid']
    require(spuid in actual_policies and spuid in deleted,'Static policy creation/rollback not witnessed')
    require(all(r['code']=='OK' for r in lines(static/'before.ndjson')+lines(static/'recovered.ndjson')),'Static baseline/recovery did not succeed')
    require(len(lines(static/'new-blocked.ndjson'))==5 and all(r['code']!='OK' for r in lines(static/'new-blocked.ndjson')),'Static new flow not denied')
    require(all(r['order_confirmed'] for r in lines(static/'shopping.ndjson')),'Real checkout broken during static policy')
    require(len(lines(static/'before.ndjson'))==len(lines(static/'recovered.ndjson'))==len(lines(static/'shopping.ndjson'))==3,'Static baseline/checkout/recovery count differs')
    require(len(lines(static/'allowed.ndjson'))==3 and all(r['code']!='OK' for r in lines(static/'allowed.ndjson')),'L4 same-SA/different-label control missing')
    established=[r['code'] for r in lines(static/'persistent.ndjson') if r['started_ns']>=read(static/'acceptance.json')['policy_ack_ns']]
    require(established==read(static/'acceptance.json')['established_calls_started_after_ack'],'Established-channel summary differs from receipts')
    result=[];native_verified=0;mode_totals={};all_subjects=set()
    for case in state['cases']:
        require(case['passed'] and all(case[k]==next(p for p in plan['cases'] if p['id']==case['id'])[k] for k in ['mode','round','node']),'Case metadata differs from registered condition')
        d=run/case['id'];src=read(d/'source-pod.json');uid=src['metadata']['uid'];require(uid not in all_subjects,'Source Pod reused across conditions');all_subjects.add(uid)
        require(src['spec']['serviceAccountName']=='default','Source identity unexpected')
        source=lines(d/'source.ndjson');approved=lines(d/'allowed.ndjson');orders=lines(d/'shopping.ndjson');recovered=lines(d/'recovered.ndjson')
        require(len(source)==len(approved)==30 and len(orders)==18 and len(recovered)==3,'Receipt cardinality differs')
        require(all(r['code']=='OK' and r['transaction_id'] for r in approved+recovered),'Approved RPC or recovery failed')
        require(all(r['order_confirmed'] and r['status']==200 for r in orders),'Real shopping failed')
        decisions=lines(d/'decisions.ndjson');wanted={r['raw_sha256'] for r in decisions};evidence={}
        for path in d.glob('raw-*.ndjson'):
            with path.open(encoding='utf-8') as f:
                for line in f:
                    h=hashlib.sha256(line.encode()).hexdigest()
                    if h in wanted:evidence[h]=json.loads(line)
        require(set(evidence)==wanted,'Decision raw references missing')
        identity={'subject':['boutique',src['spec']['serviceAccountName']],'created_ns':timestamp(src['metadata']['creationTimestamp']),'deleted_ns':None}
        for record in decisions:
            raw=evidence[record['raw_sha256']];native=raw['process_kprobe'];proc=native['process'];sock=next(a['sock_arg'] for a in native['args'] if 'sock_arg' in a)
            e=record['observation'];require(e['timestamp_ns']==timestamp(raw['time']) and e['pod_uid']==proc['pod']['uid']==uid,'Native time/UID differs')
            require(native['policy_name']=='boutique-tcp-connect' and native['function_name'] in ['tcp_connect','tcp_sendmsg'],'Native hook differs')
            require(e['event_type']==('tcp_connect_attempt' if native['function_name']=='tcp_connect' else 'tcp_send'),'Hook/event mapping differs')
            require(record['source_uid']==uid and record['subject']==['boutique','default'],'Recorded source identity differs')
            require(e['binary']==proc.get('binary') and e['exec_id']==proc.get('exec_id') and proc['pod']['namespace']=='boutique','Native process identity differs')
            destination=ipaddress.ip_address(sock['daddr'])
            if isinstance(destination,ipaddress.IPv6Address) and destination.ipv4_mapped:destination=destination.ipv4_mapped
            require((str(destination),sock['dport']) in addresses and e['destination_service']=='paymentservice','Native target is not payment')
            expected=Reference([e],policy,model,{uid:identity}).decision(0)
            require(record['identity']==identity and record['high']==expected[0] and 'serviceaccount_policy_deviation' in expected[0],'Native evidence does not support identity alert')
            require(0<=record['decision_ns']-record['received_ns']<20*10**9,'Invalid controller delay')
            native_verified+=1
        stats=read(d/'adapter-stats.json');require(not stats['error'],'Adapter error')
        if case['mode']=='auto':
            actions=[r for r in decisions if r['action']=='quarantined'];require(len(actions)==1 and len(case['actions'])==1,'Exactly one automatic action required')
            action=actions[0];lease=action['lease'];pol=actual_policies.get(lease['policy_uid']);require(pol is not None and lease['policy_uid'] in deleted,'Auto creation/rollback not witnessed')
            require(pol['metadata']['annotations']['lab.kernel-notes.io/owner']==state['run_id'],'Policy owner differs')
            require(pol['spec']['podSelector']=={'matchLabels':{'lab.kernel-notes.io/subject':src['metadata']['labels']['lab.kernel-notes.io/subject']}},'Wrong isolation selector')
            require(set(pol['spec']['policyTypes'])=={'Ingress','Egress'} and not pol['spec'].get('ingress') and not pol['spec'].get('egress'),'Isolation policy does not deny both directions')
            later=[r for r in source if r['started_ns']>lease['ack_ns']+3*10**9];require(len(later)>=10 and all(r['code']!='OK' for r in later),'Sustained new-flow blocking missing')
            failed=[r for r in source if r['code']!='OK' and r['started_ns']>=lease['ack_ns']]
            latency={'decision_to_api_ack_ms':(lease['ack_ns']-action['decision_ns'])/1e6,
                     'raw_event_to_decision_wall_ms':(action['decision_ns']-action['event_ns'])/1e6,
                     'first_failed_rpc_completion_minus_ack_wall_ms':(failed[0]['time_ns']-lease['ack_ns'])/1e6 if failed else None,
                     'note':'Cross-node wall-clock deltas approximate; RPC failure completion includes request deadline and probe cadence, not exact datapath activation time'}
        else:
            require(not case['actions'] and all(r['code']=='OK' for r in source),'Control/watch connectivity changed');latency=None
            require(bool(decisions) if case['mode']=='watch' else not decisions,'Detector mode did not match protocol')
        r={'case_id':case['id'],'mode':case['mode'],'source_success':sum(x['code']=='OK' for x in source),'source_failed':sum(x['code']!='OK' for x in source),
           'normal_rpc_success':len(approved),'real_checkout_success':len(orders),'rollback_rpc_success':len(recovered),'native_alerts_verified':len(decisions),
           'checkout_http_p95_ms':sorted(x['checkout_http_ms'] for x in orders)[int(.95*(len(orders)-1))],'latency':latency}
        result.append(r)
        m=mode_totals.setdefault(case['mode'],{'runs':0,'source_success':0,'source_failed':0,'normal_rpc_success':0,'real_checkout_success':0})
        m['runs']+=1
        for name in ['source_success','source_failed','normal_rpc_success','real_checkout_success']:m[name]+=r[name]
    return {'passed':True,'scope':'S2 NetworkPolicy lab pilot, nine conditions; not complete live v2.1 or L7/mTLS authorization','run_id':state['run_id'],
            'protocol_id':plan['protocol_id'],'graceful_cleanup_witness_required':bool(plan.get('cleanup_witness_required')),
            'mode_totals':mode_totals,'native_decisions_verified':native_verified,'actual_policy_creations_and_deletions_verified':True,'application_preserved':True,
            'static_established_after_ack_codes':established,'cases':result,
            'auditor_sha256':sha(Path(__file__)),'reference_sha256':sha(LAB/'detection/semantic_reference.py')}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('run',type=Path);p.add_argument('--report',type=Path,required=True);a=p.parse_args();result=audit(a.run)
    a.report.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');print(json.dumps({k:v for k,v in result.items() if k!='cases'}))
