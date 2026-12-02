"""Reproduce old v2 edge cases and their v2.1 repairs without touching data."""
import copy,json
import improve_v2 as old
import harden_v21 as new

model={'observed_train_exec_binaries':[],'allowed_edges':[['checkoutservice','paymentservice'],['cartservice','redis-cart']]}
policy=old.v1.read(old.HERE/'policy-v2.json')
fixed=new.policy()


def e(t=0,**kw):
    return {'timestamp_ns':t*new.NS,'event_type':'process_exec','binary':'/bin/sh','file_path':None,'exec_id':'shell',
            'parent_exec_id':None,'pod_uid':'pod','namespace':'boutique','destination_service':None,'source_service_role':None,**kw}


def attempt(fn):
    try:return {'returned':fn()}
    except (ValueError,TypeError,KeyError) as err:return {'rejected':type(err).__name__,'reason':str(err)}


def missing_uid(engine):
    engine.predict(e(pod_uid=None))
    return engine.predict(e(t=1,pod_uid=None,binary='/usr/bin/curl',exec_id='curl',parent_exec_id='shell'))[0]


def reversed_incident(cls):
    i=cls(10);i.add(e(t=20),'rule','high',{});i.add(e(t=1),'rule','high',{})
    return {'first_ns':i.records[0]['first_ns'],'last_ns':i.records[0]['last_ns']}


edge=e(event_type='tcp_send',binary='/app/client',source_service_role='cartservice',destination_service='shippingservice')
p_old=copy.deepcopy(policy);p_old['high_rules']=[]
p_new=copy.deepcopy(fixed);p_new['high_rules']=[]
rows=[
 {'case':'known-role prohibited edge outside payment','old':attempt(lambda:old.Engine(policy,model,{}).predict(edge)[0]),'fixed':attempt(lambda:new.Engine(fixed,model,{}).predict(edge)[0])},
 {'case':'two processes without Pod UID','old':attempt(lambda:missing_uid(old.Engine(policy,model,{}))),'fixed':attempt(lambda:missing_uid(new.Engine(fixed,model,{})))},
 {'case':'RFC3339 with nine fractional digits','old':attempt(lambda:old.ns('2026-12-02T00:00:00.123456789Z')%new.NS),'fixed':attempt(lambda:new.timestamp_ns('2026-12-02T00:00:00.123456789Z')%new.NS)},
 {'case':'incident receives reversed time','old':attempt(lambda:reversed_incident(old.Incidents)),'fixed':attempt(lambda:reversed_incident(new.Incidents))},
 {'case':'empty enabled high rules','old':attempt(lambda:old.Engine(p_old,model,{}).predict(e(event_type='file_read_permission',file_path='/token'))[0]),'fixed':attempt(lambda:new.Engine(p_new,model,{}).predict(e(event_type='file_read_permission',file_path='/token'))[0])},
]
print(json.dumps({'scope':'Synthetic counterexamples, not fresh attack telemetry','cases':rows},ensure_ascii=False,indent=2))
