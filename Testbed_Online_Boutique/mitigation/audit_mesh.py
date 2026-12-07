"""Independent read-only mesh audit: receipts, actual policies, peer SAN and RBAC logs."""
import argparse,hashlib,json,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'detection'))
from semantic_release_gate import timestamp

def need(v,m):
    if not v:raise ValueError(m)
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def rows(p):return [json.loads(s) for s in p.read_text(encoding='utf-8').splitlines() if s.strip()]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def audit(run):
    status=read(run/'status.json');plan=read(run/'protocol.json')
    need(status['status']=='completed' and not status['cleanup_errors'] and len(status['cases'])==3,'Mesh run not complete')
    need(read(run/'application-before.json')==read(run/'application-after.json'),'Business Pod state changed')
    if plan.get('cleanup_witness_required'):
        need(read(run/'cleanup-witness.json')['passed'] and read(run/'wrapper-cleanup-witness.json')['passed'],'Graceful cleanup witnesses missing')
        need(read(run/'cleanup-witness.json')['observed_ns']<=status['finished_ns'],'Run finished before graceful cleanup')
    for name,digest in plan['sha256'].items():need(sha(run/'source'/name)==digest,'Source snapshot differs: '+name)
    need(read(run/'peer-authentication.json')['spec']=={'selector':{'matchLabels':{'app':'paymentservice'}},'mtls':{'mode':'STRICT'}},'Wrong TLS selector/mode')
    need(len(rows(run/'plaintext-rejected.ndjson'))==3 and all(r['code']!='OK' for r in rows(run/'plaintext-rejected.ndjson')),'Plaintext negative control failed')
    src=read(run/'source-pod.json');approved=read(run/'approved-probe.json')
    need(src['spec']['serviceAccountName']=='default' and approved['spec']['serviceAccountName']=='checkoutservice','Caller identities unexpected')
    need(approved['metadata']['labels']['app']!='checkoutservice','Approved probe would join actual checkout Service')
    result=[];trial_uids=[]
    for rec in status['cases']:
        need(rec['passed'],'A mesh round did not pass')
        d=run/('r'+str(rec['round']));source=rows(d/'source-persistent.ndjson');good=rows(d/'approved-persistent.ndjson');orders=rows(d/'shopping.ndjson')
        need(len(source)==len(good)==30 and len(orders)==5,'Receipt count differs')
        need(all(r['persistent'] for r in source+good),'Client did not retain gRPC channel')
        need(all(r['code']=='OK' and r['transaction_id'] for r in good+rows(d/'before.ndjson')+rows(d/'recovered.ndjson')),'Authorized/control/rollback RPC failed')
        need(len(rows(d/'before.ndjson'))==len(rows(d/'recovered.ndjson'))==3,'Baseline/rollback receipt count differs')
        need(all(r['order_confirmed'] and r['status']==200 for r in orders),'Real checkout failed')
        ack=rec['policy_ack_ns'];later=[r for r in source if r['started_ns']>ack+3*10**9]
        need(len(later)>=10 and all(r['code']=='PERMISSION_DENIED' for r in later),'Sustained per-RPC authorization denial missing')
        need(any(r['code']=='OK' and r['time_ns']<ack for r in source),'Existing channel was not exercised before policy')
        pol=read(d/'authorization-policy.json');observed=read(d/'policy-observed.json')
        trial_uids.append(pol['metadata']['uid'])
        need(pol['metadata']['uid']==observed['metadata']['uid'] and pol['spec']==observed['spec'],'Actual API policy differs')
        need(pol['metadata']['annotations']['lab.kernel-notes.io/owner']==status['run_id'],'Policy ownership differs')
        need(pol['spec']=={'selector':{'matchLabels':{'app':'paymentservice'}},'action':'ALLOW','rules':[{'from':[{'source':{'serviceAccounts':['boutique/checkoutservice']}}],'to':[{'operation':{'ports':['50051'],'methods':['POST'],'paths':['/hipstershop.PaymentService/Charge']}}]}]},'Wrong API/caller scope')
        logs=[]
        for line in (d/'payment-proxy.log').read_text(encoding='utf-8').splitlines():
            try:r=json.loads(line)
            except json.JSONDecodeError:continue
            if not isinstance(r,dict) or 'start' not in r:continue
            if rec['start_ns']-10**9<=timestamp(r['start'])<=source[-1]['time_ns']+2*10**9 and r.get('path')=='/hipstershop.PaymentService/Charge':logs.append(r)
        bad=[r for r in logs if r.get('peer')=='spiffe://cluster.local/ns/boutique/sa/default' and r.get('tls','').startswith('TLS')]
        accepted={r['connection'] for r in bad if r['http']=='200' and r['grpc']=='OK' and r['details']=='via_upstream'}
        denied={r['connection'] for r in bad if r['grpc'] in ['PermissionDenied','7'] and 'rbac_access_denied' in r['details']}
        need(bool(accepted) and bool(denied),'No server evidence of the mTLS source accepted before and RBAC-denied after policy')
        need(any(r.get('peer')=='spiffe://cluster.local/ns/boutique/sa/checkoutservice' and r.get('http')=='200' and r.get('tls','').startswith('TLS') for r in logs),'Authorized mTLS peer not witnessed')
        unlisted_checked=False
        if plan.get('unlisted_rpc_path_control'):
            before=rows(d/'unlisted-before.ndjson');blocked=rows(d/'unlisted-denied.ndjson');method=plan['unlisted_rpc_path_control']['method']
            need(len(before)==len(blocked)==3 and all(r['code']=='UNIMPLEMENTED' and r['method']==method for r in before) and all(r['code']=='PERMISSION_DENIED' and r['method']==method for r in blocked),'Unlisted RPC method control failed')
            method_logs=[]
            for line in (d/'payment-proxy.log').read_text(encoding='utf-8').splitlines():
                try:r=json.loads(line)
                except json.JSONDecodeError:continue
                if isinstance(r,dict) and r.get('path')==method and r.get('peer')=='spiffe://cluster.local/ns/boutique/sa/checkoutservice' and before[0]['started_ns']-10**9<=timestamp(r['start'])<=blocked[-1]['time_ns']+2*10**9:method_logs.append(r)
            need(any(r.get('grpc') in ['Unimplemented','12'] and r.get('details')=='via_upstream' for r in method_logs),'Server did not witness unlisted-method baseline')
            need(any(r.get('grpc') in ['PermissionDenied','7'] and 'rbac_access_denied' in r.get('details','') for r in method_logs),'Server did not witness unlisted-method RBAC rejection')
            if plan.get('per_caller_method_baseline_convergence'):
                method_state=read(d/'unlisted-baseline-convergence.json')
                need(method_state['stable_ns']-method_state['observation_started_ns']<=30*10**9 and len(method_state['receipts'])>=3 and all(r['code']=='UNIMPLEMENTED' for r in method_state['receipts'][-3:]),'Approved caller baseline did not converge within the registered bound')
            unlisted_checked=True
        need(not read(d/'adapter-stats.json')['error'],'Native collector failed')
        converge=read(d/'recovery-convergence.json');need(converge['stable_ns']-converge['delete_ack_ns']<=30*10**9,'Recovery exceeded bounded convergence measurement')
        need(len(converge['receipts'])>=3 and all(r['code']=='OK' for r in converge['receipts'][-3:]),'Recovery did not reach three consecutive successful probes')
        result.append({'round':rec['round'],'source_ok':sum(r['code']=='OK' for r in source),'source_permission_denied':sum(r['code']=='PERMISSION_DENIED' for r in source),
                       'allowed_sa_unlisted_method_checked':unlisted_checked,
                       'approved_caller_baseline_transition_codes':[r['code'] for r in read(d/'unlisted-baseline-convergence.json')['receipts']] if plan.get('per_caller_method_baseline_convergence') else None,
                       'approved_rpc_success':len(good),'real_checkout_success':len(orders),'rollback_success':len(rows(d/'recovered.ndjson')),
                       'server_rbac_denials_in_interval':sum(r['grpc'] in ['PermissionDenied','7'] and 'rbac_access_denied' in r['details'] for r in bad),
                       'recovery_convergence_ms':(converge['stable_ns']-converge['delete_ack_ns'])/1e6,'recovery_transition_codes':[r['code'] for r in converge['receipts']],
                       'accepted_server_connections':sorted(accepted),'denied_server_connections':sorted(denied),
                       'same_server_connection_success_then_denied':sorted(accepted & denied),
                       'channel_scope':'Client holds one logical gRPC channel; Envoy can drain/replace underlying server TCP connections. No same-TCP revocation assertion.'})
    final=read(run/'observer-final-context.json')
    need(final['loadgenerator']['spec']['replicas']==0 and not any(p['metadata'].get('labels',{}).get('experiment-run') for p in final['pods']['items']),'Load/probe cleanup incomplete')
    auth=final['authorizationpolicies']['items'];peer=final['peerauthentications']['items']
    need(len(auth)==len(peer)==1 and auth[0]['metadata']['uid']==status['deployed_authorization']['uid'] and peer[0]['metadata']['uid']==read(run/'peer-authentication.json')['metadata']['uid'],'Wrong final guard state')
    need(not any(p['metadata']['uid'] in trial_uids for p in auth),'Trial policy remains after rollback')
    need(not final['networkpolicies']['items'],'Unexpected L4 policy remains')
    for node in final['nodes']['items']:
        cs={c['type']:c['status'] for c in node['status']['conditions']};need(cs.get('Ready')=='True' and not any(cs.get(t)=='True' for t in ['MemoryPressure','DiskPressure','PIDPressure']),'Final node unhealthy')
    for role in ['checkoutservice','paymentservice']:
        pods=[p for p in final['pods']['items'] if p['metadata'].get('labels',{}).get('app')==role]
        need(len(pods)==1,'Final replica count differs: '+role)
        statuses=pods[0]['status'].get('containerStatuses',[])+pods[0]['status'].get('initContainerStatuses',[])
        need(any(c['name']=='istio-proxy' and c['ready'] for c in statuses),'Final proxy not ready: '+role)
    orders=rows(run/'deployed/shopping.ndjson');denied=rows(run/'deployed/source-denied.ndjson')
    need(len(orders)==5 and len(denied)==3 and all(r['order_confirmed'] for r in orders) and all(r['code']=='PERMISSION_DENIED' for r in denied),'Deployed guard not verified')
    activation=read(run/'deployed/activation-convergence.json')
    need(len(activation['receipts'])>=3 and all(r['code']=='PERMISSION_DENIED' for r in activation['receipts'][-3:]),'Final guard did not reach consecutive real RPC denials')
    need(activation['stable_ns']-activation['observation_started_ns']<=30*10**9,'Final guard probe-convergence limit exceeded')
    return {'passed':True,'run_id':status['run_id'],'protocol_id':plan['protocol_id'],'graceful_cleanup_witness_required':bool(plan.get('cleanup_witness_required')),'scope':'Three scheduled mTLS/L7 authorization canaries; not detector-triggered AuthorizationPolicy or a formal performance benchmark','rounds':result,'plaintext_rejected':3,'business_preserved':True,'deployed_guard_checked':True,'auditor_sha256':sha(Path(__file__))}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('run',type=Path);p.add_argument('--report',type=Path,required=True);a=p.parse_args();result=audit(a.run);a.report.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8');print(json.dumps(result))
