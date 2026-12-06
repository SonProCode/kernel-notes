"""UID-conditional deletion and bounded lab Istio AuthorizationPolicy leases."""
import json,subprocess,time,uuid
from gd6_common import HERE,NS,OWNER,need,k,get,save


def delete(kind,plural,name,uid,owner):
    need(name.startswith('gd6-') and plural in ['authorizationpolicies','peerauthentications'],'Refuse unrelated mesh resource')
    p=get('-n',NS,'get',kind,name)
    need(p['metadata']['uid']==uid and p['metadata'].get('annotations',{}).get(OWNER)==owner,'Mesh policy ownership/UID differs')
    return k('delete','--raw',f'/apis/security.istio.io/v1/namespaces/{NS}/{plural}/{name}','-f','-',body={'apiVersion':'v1','kind':'DeleteOptions','preconditions':{'uid':uid}})


def authorization(owner,out,ttl=120):
    body={'apiVersion':'security.istio.io/v1','kind':'AuthorizationPolicy','metadata':{'name':'gd6-pay-auth-'+uuid.uuid4().hex[:16],'namespace':NS,'annotations':{OWNER:owner}},
          'spec':{'selector':{'matchLabels':{'app':'paymentservice'}},'action':'ALLOW','rules':[{'from':[{'source':{'serviceAccounts':['boutique/checkoutservice']}}],
             'to':[{'operation':{'ports':['50051'],'methods':['POST'],'paths':['/hipstershop.PaymentService/Charge']}}]}]}}
    requested=time.time_ns();p=json.loads(k('create','-f','-','-o','json',body=body));ack=time.time_ns()
    lease={'kind':'authorizationpolicy','plural':'authorizationpolicies','name':p['metadata']['name'],'uid':p['metadata']['uid'],'owner':owner,'requested_ns':requested,'ack_ns':ack,'ttl_seconds':ttl}
    path=out/'authorization-lease.json'
    try:
        save(out/'authorization-policy.json',p);save(path,lease)
        if ttl:subprocess.run(['systemd-run','--quiet','--collect','--unit='+lease['name']+'-rollback','--on-active='+str(ttl)+'s','--timer-property=AccuracySec=1s','--timer-property=RandomizedDelaySec=0','/usr/bin/python3',str(HERE/'rollback_mesh.py'),str(path)],check=True,capture_output=True,timeout=15)
    except BaseException:delete(lease['kind'],lease['plural'],lease['name'],lease['uid'],owner);raise
    return lease
