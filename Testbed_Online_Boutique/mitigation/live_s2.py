"""Live S2-only adapter: native TCP -> frozen v2.1 identity rule -> bounded action.

S2 is stateless per observation. Stateful process/R5 rules stay offline here.
No receipts, labels, actor names or scenario fields enter prediction.
"""
import hashlib,ipaddress,json,queue,subprocess,sys,threading,time
from pathlib import Path
from gd6_common import get,quarantine,need,OPTIN,SUBJECT

HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE/'vendor'),str(HERE/'frozen-core')]
import harden_v21 as core


class LiveS2:
    def __init__(self,out,owner,mode):
        need(mode in ['observe','watch','auto'],'Unsupported mode')
        self.out,self.owner,self.mode=out,owner,mode;self.stop=threading.Event();self.q=queue.Queue(maxsize=20000)
        self.failed=None;self.processes=[];self.readers=[];self.actions=[];self.seen=set();self.last_refresh=0;self.thread=None;self.closed=False
        self.policy=core.policy();self.model=json.loads((HERE/'frozen-core/model.json').read_text())
        self.events=open(out/'decisions.ndjson','w',buffering=1);self.handles=[];self.ready=threading.Event()
        self.stats={'raw_lines':0,'s2_eligible_events':0,'violations':0,'stale_or_future_abstained':0,'unknown_identity_abstained':0}
    def refresh(self):
        pods=get('-n','boutique','get','pods')['items'];self.pods={p['metadata']['uid']:p for p in pods}
        svc=get('-n','boutique','get','service','paymentservice');slices=get('-n','boutique','get','endpointslices','-l','kubernetes.io/service-name=paymentservice')['items']
        self.addresses={(ip,port['port']) for ip in svc['spec'].get('clusterIPs',[svc['spec']['clusterIP']]) for port in svc['spec']['ports']}
        for s in slices:
            for ep in s.get('endpoints',[]):
                for ip in ep['addresses']:
                    for port in s['ports']:
                        if port.get('port'):self.addresses.add((ip,port['port']))
        self.last_refresh=time.monotonic()
    def start(self):
        self.refresh();agents=get('-n','telemetry','get','pods','-l','app.kubernetes.io/name=tetragon')['items'];need(len(agents)==2,'Expected two agents')
        from datetime import datetime,timezone
        since=datetime.now(timezone.utc).isoformat()
        for pod in agents:
            node=pod['spec']['nodeName'];raw=open(self.out/('raw-'+node+'.ndjson'),'w',buffering=1);err=open(self.out/('raw-'+node+'.stderr'),'w');self.handles.extend([raw,err])
            p=subprocess.Popen(['k3s','kubectl','-n','telemetry','logs',pod['metadata']['name'],'-c','export-stdout','--since-time='+since,'-f'],stdout=subprocess.PIPE,stderr=err,text=True,bufsize=1)
            self.processes.append(p)
            def read(process=p,file=raw):
                try:
                    for line in process.stdout:
                        file.write(line);self.stats['raw_lines']+=1
                        try:self.q.put_nowait((time.time_ns(),line))
                        except queue.Full:self.failed='Live queue overflow; actions disarmed';return
                except Exception as error:self.failed=str(error)
                finally:
                    if not self.stop.is_set():self.failed='Collector exited before requested stop'
            t=threading.Thread(target=read,daemon=True);t.start();self.readers.append(t)
        self.thread=threading.Thread(target=self.loop,daemon=True);self.thread.start();need(self.ready.wait(15),'Live adapter did not start')
    def loop(self):
        self.ready.set()
        try:
            while not self.stop.is_set():
                if self.failed:return
                try:received,line=self.q.get(timeout=.5)
                except queue.Empty:continue
                if time.monotonic()-self.last_refresh>2:self.refresh()
                raw=json.loads(line);p=raw.get('process_kprobe')
                if not p or p.get('policy_name')!='boutique-tcp-connect' or p.get('function_name') not in ['tcp_connect','tcp_sendmsg']:continue
                proc=p.get('process') or {};pod=proc.get('pod') or {}
                if pod.get('namespace')!='boutique':continue
                sock=next((a['sock_arg'] for a in p.get('args',[]) if 'sock_arg' in a),None)
                if not sock:continue
                try:
                    ip=ipaddress.ip_address(sock.get('daddr'));ip=str(ip.ipv4_mapped or ip) if isinstance(ip,ipaddress.IPv6Address) else str(ip)
                except ValueError:continue
                if (ip,sock.get('dport')) not in self.addresses:continue
                ts=core.timestamp_ns(raw['time']);now=time.time_ns();self.stats['s2_eligible_events']+=1
                if now-ts>15*10**9 or ts-now>2*10**9:
                    self.stats['stale_or_future_abstained']+=1;continue
                source=self.pods.get(pod.get('uid'))
                if not source:
                    self.refresh();source=self.pods.get(pod.get('uid'))
                if not source or source['metadata'].get('deletionTimestamp'):
                    self.stats['unknown_identity_abstained']+=1;continue
                uid=source['metadata']['uid'];sa=source['spec'].get('serviceAccountName')
                if not sa:self.stats['unknown_identity_abstained']+=1;continue
                e={'timestamp_ns':ts,'event_type':'tcp_connect_attempt' if p['function_name']=='tcp_connect' else 'tcp_send',
                   'pod_uid':uid,'namespace':'boutique','binary':proc.get('binary'),'exec_id':proc.get('exec_id'),
                   'parent_exec_id':(p.get('parent') or {}).get('exec_id'),'file_path':None,'source_service_role':None,'destination_service':'paymentservice'}
                identities={uid:{'subject':['boutique',sa],'created_ns':core.timestamp_ns(source['metadata']['creationTimestamp']),'deleted_ns':None}}
                if self.mode=='observe':continue
                high,notice,coverage=core.Engine(self.policy,self.model,identities).predict(e)
                if 'serviceaccount_policy_deviation' not in high:continue
                self.stats['violations']+=1
                record={'event_ns':ts,'received_ns':received,'decision_ns':time.time_ns(),'source_uid':uid,'source_name':source['metadata']['name'],
                        'subject':['boutique',sa],'high':high,'observation':e,'identity':identities[uid],'raw_sha256':hashlib.sha256(line.encode()).hexdigest(),'action':'observe'}
                if self.mode=='auto' and uid not in self.seen:
                    self.seen.add(uid)
                    if source['metadata'].get('annotations',{}).get(OPTIN)=='true':
                        need(not self.actions,'This lab responder allows at most one quarantined source at a time')
                        lease=quarantine(source,self.owner,self.out,ttl=120,action_gate=lambda:self.action_gate(ts));self.actions.append(lease);record.update(action='quarantined',lease=lease)
                    else:record['action']='abstain_outside_optin_scope'
                self.events.write(json.dumps(record)+'\n')
        except BaseException as error:self.failed=type(error).__name__+': '+str(error)
    def action_gate(self,event_ns):
        need(not self.failed and not self.stop.is_set(),'Collector unhealthy/stopping; action disarmed')
        age=time.time_ns()-event_ns
        need(-2*10**9<=age<=15*10**9,'Event became stale/future before policy mutation; action disarmed')
    def close(self):
        if self.closed:return
        self.stop.set()
        for p in self.processes:
            p.terminate()
        for p in self.processes:
            try:p.wait(timeout=10)
            except subprocess.TimeoutExpired:p.kill();p.wait()
        for t in self.readers:t.join(timeout=5)
        if self.thread:
            self.thread.join(timeout=45)
            need(not self.thread.is_alive(),'Live worker did not stop')
        self.events.close()
        for f in self.handles:f.close()
        self.closed=True
        self.stats['unprocessed_queue_on_close']=self.q.qsize()
        (self.out/'adapter-stats.json').write_text(json.dumps({'stats':self.stats,'error':self.failed},indent=2)+'\n')
