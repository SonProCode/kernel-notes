"""Verify every native decision/reason from label-free observations.

No production predictor imports. Scores/incident consistency remain the job of
audit_v21.py; this gate adds semantic prediction and metadata verification.
"""
import argparse
from collections import defaultdict
from datetime import datetime,timezone
import csv,gzip,hashlib,ipaddress,json
from pathlib import Path
import time
from semantic_reference import Reference,compare_record,validate_policy,require

HERE=Path(__file__).resolve().parent
LAB=HERE.parent
DATA=LAB/'derived/gd5-prep-v1'
FIELDS=('timestamp_ns','event_type','binary','file_path','exec_id','parent_exec_id','pod_uid','namespace','destination_service','source_service_role')
read=lambda p:json.loads(p.read_text(encoding='utf-8'))


def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024**2),b''):h.update(b)
    return h.hexdigest()


def verify_sums(root):
    entries={}
    for line in (root/'SHA256SUMS').read_text(encoding='utf-8').splitlines():
        digest,name=line.split('  ',1)
        path=(root/name).resolve()
        require(path.is_relative_to(root.resolve()) and name not in entries,'Unsafe/duplicate checksum path')
        require(sha(path)==digest,'Checksum differs: '+str(path))
        entries[name]=digest
    actual={p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file() and p!=root/'SHA256SUMS'}
    require(set(entries)==actual,'Checksum inventory is incomplete or has unexpected files')
    return len(entries)


def timestamp(s):
    base=s[:19];rest=s[19:];fraction=''
    if rest.startswith('.'):
        end=1
        while end<len(rest) and rest[end].isdigit():end+=1
        fraction,rest=rest[1:end],rest[end:]
    require(len(fraction)<=9,'Too much timestamp precision')
    dt=datetime.fromisoformat(base+rest.replace('Z','+00:00')).astimezone(timezone.utc)
    delta=dt-datetime(1970,1,1,tzinfo=timezone.utc)
    return (delta.days*86400+delta.seconds)*10**9+int(fraction.ljust(9,'0') or '0')


def ip(s):
    try:
        a=ipaddress.ip_address(s)
        return str(a.ipv4_mapped or a) if isinstance(a,ipaddress.IPv6Address) else str(a)
    except (ValueError,TypeError):return None


def addresses(items):
    result=defaultdict(set)
    for obj in items:
        if obj['kind']=='Service':
            for address in obj['spec'].get('clusterIPs',[obj['spec'].get('clusterIP')]):
                if not ip(address):continue
                for p in obj['spec']['ports']:
                    if p.get('protocol','TCP')=='TCP':result[(ip(address),p['port'])].add(obj['metadata']['name'])
        elif obj['kind']=='EndpointSlice':
            service=obj['metadata']['labels'].get('kubernetes.io/service-name')
            for endpoint in obj.get('endpoints',[]):
                for address in endpoint.get('addresses',[]):
                    for p in obj.get('ports',[]):
                        if service and p.get('port') and p.get('protocol','TCP')=='TCP':result[(ip(address),p['port'])].add(service)
    return dict(result)


def context(run):
    before=read(run/'boutique-before.json')['items'];after=read(run/'boutique-after.json')['items']
    b={p['metadata']['uid']:p for p in before if p['kind']=='Pod'}
    a={p['metadata']['uid']:p for p in after if p['kind']=='Pod'}
    identities={}
    for uid,p in b.items():
        q=a.get(uid)
        subject=[p['metadata']['namespace'],p['spec'].get('serviceAccountName')]
        if not subject[1] or not q or subject!=[q['metadata']['namespace'],q['spec'].get('serviceAccountName')]:continue
        deleted=[timestamp(x['metadata']['deletionTimestamp']) for x in [p,q] if x['metadata'].get('deletionTimestamp')]
        identities[uid]={'subject':subject,'created_ns':timestamp(p['metadata']['creationTimestamp']),'deleted_ns':min(deleted) if deleted else None}
    with (LAB/'experiments/expected-communications.csv').open(encoding='utf-8') as f:rows=list(csv.DictReader(f))
    roles={r[k] for r in rows for k in ['source','destination']}
    source_roles={uid:p['metadata'].get('labels',{}).get('app') for uid,p in b.items() if p['metadata'].get('labels',{}).get('app') in roles}
    mapping=addresses(before)
    require(mapping==addresses(after),'Service mapping changed')
    nodes={ip(x['address']) for node in read(run/'nodes-before.json')['items'] for x in node['status'].get('addresses',[]) if x['type'] in ['InternalIP','ExternalIP']}
    return identities,source_roles,mapping,nodes


def verify_case(data,case,out,p,model):
    rid=case['run_id'];run=LAB/'runs'/rid
    input_hashes=read(data/'input-checksums.json')
    for name in ['boutique-before.json','boutique-after.json','nodes-before.json']:
        key=f'runs/{rid}/{name}' if data==DATA else name
        require(sha(run/name)==input_hashes[key],'Source metadata changed: '+key)
    matrix='experiments/expected-communications.csv'
    require(sha(LAB/matrix)==read(DATA/'input-checksums.json')[matrix],'Prior communication matrix changed')
    identities,roles,mapping,nodes=context(run)
    saved=read(out/f'identities/{rid}.json')
    require(saved['identities']==identities,'Identity enrichment does not reproduce')
    for when in ['before','after']:
        require(saved[when+'_sha256']==sha(run/f'boutique-{when}.json'),'Identity snapshot hash mismatch')
    bounds=read(data/f'reports/runs/{rid}.json')
    items=[]
    with gzip.open(data/f'canonical/{rid}.ndjson.gz','rt',encoding='utf-8') as f:
        for line in f:
            e=json.loads(line)
            require(e['source_service_role']==roles.get(e['pod_uid']),'Source role enrichment mismatch')
            if e['event_type'] in ['tcp_connect_attempt','tcp_send']:
                sock=e['socket'] or {};address=sock.get('dst_ip');port=sock.get('dst_port')
                targets=mapping.get((address,port),set())
                service=next(iter(targets)) if len(targets)==1 else None
                cls='unresolved' if not address or not isinstance(port,int) or len(targets)>1 else 'service' if service else 'node' if address in nodes else 'other'
                require((service,cls)==(e['destination_service'],e['destination_class']),'Destination mapping mismatch')
            items.append(({k:e.get(k) for k in FIELDS},(e['raw_file'],e['raw_line'])))
    items.sort(key=lambda item:item[0]['timestamp_ns'])
    events=[e for e,ref in items]
    reference=Reference(events,p,model,identities)
    with gzip.open(out/f'alerts/{rid}.ndjson.gz','rt',encoding='utf-8') as f:records=[json.loads(s) for s in f]
    actual={(a['ref']['raw_file'],a['ref']['raw_line']):a for a in records}
    require(len(actual)==len(records),'Duplicate output reference')
    matched=set();decisions=0;covered=0;uncovered=0
    for i,(e,ref) in enumerate(items):
        if not bounds['evaluation_start_ns']<=e['timestamp_ns']<bounds['evaluation_end_ns']:continue
        expected=reference.decision(i)
        record=actual.get(ref)
        try:compare_record(expected,record)
        except ValueError as err:raise ValueError(f'{rid}:{ref[0]}:{ref[1]}: {err}') from err
        if record:
            require(record['timestamp_ns']==e['timestamp_ns'] and record['pod_uid']==e['pod_uid'],'Alert identity mismatch')
            matched.add(ref)
        if expected[2]:
            if expected[2]['protected_service_identity_known']:covered+=1
            else:uncovered+=1
        decisions+=1
    require(matched==set(actual),'Unexplained alert outside evaluation support')
    return {'run_id':rid,'decisions_verified':decisions,'full_native_events_read':len(items),'alert_reasons_verified':len(actual),
            'protected_identity_known':covered,'protected_identity_missing':uncovered,'metadata_rebuilt_without_predictor':True}


def evaluate(out):
    start=time.perf_counter()
    frozen=read(out/'frozen.json');policy=read(out/'policy.json');validate_policy(policy)
    require(policy==frozen['policy'],'Saved policy differs from frozen policy')
    for name,h in frozen['code'].items():require(sha(HERE/name)==h,'Code hash differs')
    for name,h in frozen['preserved_results'].items():require(sha(HERE/name)==h,'Historical outputs differ')
    require(sha(DATA/'SHA256SUMS')==frozen['data_checksum_manifest_sha256'],'Input checksum manifest differs from frozen release')
    inventories={'output':verify_sums(out),'main_dataset':verify_sums(DATA)}
    model=read(HERE/'results/v1/fitted.json');cases=read(DATA/'run-registry.json')
    require(len(cases)==24 and len({c['run_id'] for c in cases})==24,'Wrong main cohort')
    verified=[]
    for case in cases:
        verified.append(verify_case(DATA,case,out,policy,model));print('Semantic '+str(len(verified))+'/25 '+case['run_id'],flush=True)
    aux=LAB/'derived/gd5-admin-known-20261130'
    inventories['auxiliary_dataset']=verify_sums(aux)
    verified.append(verify_case(aux,read(aux/'run-registry.json')[0],out,policy,model))
    report={'passed':True,'production_predictor_imported':False,'ground_truth_used_in_reference_decisions':False,'cases':verified,
            'decisions_verified':sum(r['decisions_verified'] for r in verified),'events_read':sum(r['full_native_events_read'] for r in verified),
            'native_alert_records_verified':sum(r['alert_reasons_verified'] for r in verified),'policy_schema_validated':True,
            'checksum_inventories':inventories,'completed_at_utc':datetime.now(timezone.utc).isoformat(),
            'reference_sha256':sha(HERE/'semantic_reference.py'),'auditor_sha256':sha(Path(__file__)),
            'elapsed_seconds':round(time.perf_counter()-start,2),'new_blind_test':False,'live_deployment_certified':False}
    return report


def write_report(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix(path.suffix+'.tmp')
    temp.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')
    temp.replace(path)


def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--output',type=Path,default=HERE/'results/v2.1')
    ap.add_argument('--report',type=Path,default=HERE/'review/20261202/semantic-gate.json')
    args=ap.parse_args(argv);out=args.output.resolve();report=args.report.resolve()
    for root in [out,HERE/'results',LAB/'derived',LAB/'runs']:
        require(not report.is_relative_to(root.resolve()),'Audit report must be outside released outputs/input data')
    status={'passed':False,'status':'running','started_at_utc':datetime.now(timezone.utc).isoformat(),
            'reference_sha256':sha(HERE/'semantic_reference.py'),'auditor_sha256':sha(Path(__file__))}
    # Invalidate an older PASS before doing work. Interrupted/failed checks
    # cannot leave an apparently successful report from a preceding run.
    write_report(report,status)
    try:
        result=evaluate(out)
        require(result['reference_sha256']==status['reference_sha256'] and result['auditor_sha256']==status['auditor_sha256'],'Verifier changed during audit')
    except BaseException as err:
        write_report(report,{**status,'status':'failed','error':type(err).__name__+': '+str(err),
                            'completed_at_utc':datetime.now(timezone.utc).isoformat()})
        raise
    result['status']='complete'
    result['started_at_utc']=status['started_at_utc']
    write_report(report,result)
    print(json.dumps({k:v for k,v in result.items() if k!='cases'}))


if __name__=='__main__':main()
