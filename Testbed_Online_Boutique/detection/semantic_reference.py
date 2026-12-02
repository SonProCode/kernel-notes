"""Label-free reference predicates. No imports from production detector modules.

Parent context is obtained by searching immutable observation histories rather
than updating the production graph. Used for verification, not deployment.
"""
from bisect import bisect_right
from collections import defaultdict
from pathlib import PurePosixPath
import math

NS=10**9
HIGH={'serviceaccount_policy_deviation','sensitive_file_permission','shell_descendant_network_tool','declared_service_edge'}
NOTICE={'shell_exec','network_tool_exec','unseen_exec_binary'}
SHELL={'sh','bash','dash','ash','zsh','ksh'}
TOOLS={'curl','wget','nmap','nc','netcat','socat','telnet'}


def require(ok,message):
    if not ok:raise ValueError(message)


def validate_policy(p):
    require(isinstance(p,dict),'Policy must be an object')
    for key,known in [('high_rules',HIGH),('notice_rules',NOTICE)]:
        values=p.get(key)
        require(isinstance(values,list) and all(isinstance(v,str) for v in values),key+' must be a list of strings')
        require(len(values)==len(set(values)) and set(values)<=known,key+' contains unknown/duplicate rules')
    for key in ['shell_lookback_seconds','dedup_seconds','max_parent_hops']:
        value=p.get(key)
        require(type(value) is int and value>0,key+' must be a positive integer')
    require(p['max_parent_hops']<=16,'max_parent_hops exceeds verification bound 16')
    require(isinstance(p.get('protected_service'),str) and bool(p['protected_service'].strip()),'Missing protected_service')
    subjects=p.get('allowed_source_subjects')
    require(isinstance(subjects,list),'allowed_source_subjects must be a list')
    require(all(isinstance(s,list) and len(s)==2 and all(isinstance(v,str) and v.strip() for v in s) for s in subjects),'Each subject must be [namespace, serviceAccount]')
    require(len({tuple(s) for s in subjects})==len(subjects),'Duplicate subjects')
    return True


class Reference:
    def __init__(self,events,policy,model,identities):
        validate_policy(policy)
        self.events,self.p,self.model,self.identities=events,policy,model,identities
        self.allowed={tuple(x) for x in model['allowed_edges']}
        self.known_binary=set(model['observed_train_exec_binaries'])
        self.positions=defaultdict(list)
        for i,e in enumerate(events):
            require(isinstance(e.get('pod_uid'),str) and bool(e['pod_uid'].strip()),'Missing Pod UID')
            require(isinstance(e.get('namespace'),str) and bool(e['namespace'].strip()),'Missing namespace')
            require(type(e.get('timestamp_ns')) is int and e['timestamp_ns']>=0,'Invalid time')
            require(i==0 or e['timestamp_ns']>=events[i-1]['timestamp_ns'],'Unsorted stream')
            if e.get('exec_id'):self.positions[(e['pod_uid'],e['exec_id'])].append(i)

    def decision(self,i):
        e=self.events[i];p=self.p;kind=e['event_type'];now=e['timestamp_ns'];uid=e['pod_uid']
        high=set();notice=set();coverage={}
        base=PurePosixPath(e.get('binary') or '').name
        if kind=='process_exec':
            if base in SHELL:notice.add('shell_exec')
            if base in TOOLS:notice.add('network_tool_exec')
            if e.get('binary') and e['binary'] not in self.known_binary:notice.add('unseen_exec_binary')
        if kind=='file_read_permission' and e.get('file_path'):high.add('sensitive_file_permission')
        if kind in ('tcp_connect_attempt','tcp_send'):
            source,dest=e.get('source_service_role'),e.get('destination_service')
            if source and dest and (source,dest) not in self.allowed:high.add('declared_service_edge')
            if dest==p['protected_service']:
                identity=self.identities.get(uid)
                valid=bool(identity and identity['subject'][0]==e['namespace'] and identity['created_ns']<=now and
                           (identity['deleted_ns'] is None or now<identity['deleted_ns']))
                coverage={'protected_service_identity_known':valid}
                if valid and identity['subject'] not in p['allowed_source_subjects']:high.add('serviceaccount_policy_deviation')
        if kind=='process_exec' and base in TOOLS:
            parent=e.get('parent_exec_id');visited=set()
            for _ in range(p['max_parent_hops']):
                if not parent or parent in visited:break
                visited.add(parent)
                positions=self.positions.get((uid,parent),[])
                offset=bisect_right(positions,i)-1
                if offset<0:break
                observation=self.events[positions[offset]]
                age=now-observation['timestamp_ns']
                if 0<=age<=p['shell_lookback_seconds']*NS and PurePosixPath(observation.get('binary') or '').name in SHELL:
                    high.add('shell_descendant_network_tool');break
                parent=observation.get('parent_exec_id')
        return sorted(high&set(p['high_rules'])),sorted(notice&set(p['notice_rules'])),coverage


def compare_record(expected,record):
    high,notice,_=expected
    actual_high=record.get('high',[]) if record else []
    actual_notice=record.get('notices',[]) if record else []
    require(len(actual_high)==len(set(actual_high)) and len(actual_notice)==len(set(actual_notice)),'Duplicate rule tag')
    require(sorted(actual_high)==high and sorted(actual_notice)==notice,'Alert decision/reason does not match observed evidence')
    return True
