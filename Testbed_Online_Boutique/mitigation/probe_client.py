"""Synthetic lab gRPC and real frontend checkout probes. Receipts are NOT detector inputs."""
import argparse,hashlib,http.cookiejar,json,sys,time,urllib.request,urllib.parse,uuid
from pathlib import Path

def emit(**r):print(json.dumps({'time_ns':time.time_ns(),**r}),flush=True)

def charge(ip,calls,persistent):
    sys.path[:0]=['/tmp/gd4-s2/deps','/tmp/gd4-s2/api']
    import grpc,demo_pb2,demo_pb2_grpc
    fixture=json.loads(Path('/tmp/gd4-s2/fixture.json').read_text())
    need_ip=__import__('ipaddress').ip_address(ip)
    if need_ip not in __import__('ipaddress').ip_network('10.43.0.0/16'):raise ValueError('Target outside lab Service CIDR')
    channel=None
    try:
        for i in range(calls):
            if channel is None:channel=grpc.insecure_channel(ip+':50051',options=[('grpc.enable_retries',0)])
            request=demo_pb2.ChargeRequest(amount=demo_pb2.Money(currency_code='USD',units=1,nanos=(i+1)*1000000),credit_card=demo_pb2.CreditCardInfo(**fixture['credit_card']))
            begin=time.time_ns();tick=time.monotonic();code='OK';error=None;transaction=None
            try:transaction=str(uuid.UUID(demo_pb2_grpc.PaymentServiceStub(channel).Charge(request,timeout=3).transaction_id))
            except grpc.RpcError as e:code=e.code().name;error=e.details()
            emit(kind='charge',index=i,started_ns=begin,code=code,error=error,transaction_id=transaction,
                 duration_ms=(time.monotonic()-tick)*1000,persistent=persistent,payload_sha256=hashlib.sha256(request.SerializeToString(deterministic=True)).hexdigest())
            if not persistent:channel.close();channel=None
            time.sleep(max(0,2-(time.monotonic()-tick)))
    finally:
        if channel:channel.close()

def shopping(ip,calls):
    if __import__('ipaddress').ip_address(ip) not in __import__('ipaddress').ip_network('10.43.0.0/16'):raise ValueError('Target outside lab')
    for i in range(calls):
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        start=time.time_ns();tick=time.monotonic();status=None;ok=False;error=None
        try:
            def req(path,body=None):
                with opener.open('http://'+ip+path,data=None if body is None else urllib.parse.urlencode(body).encode(),timeout=5) as r:return r.status,r.read().decode()
            req('/');req('/cart',{'product_id':'0PUK6V6EV0','quantity':1})
            checkout_tick=time.monotonic()
            status,text=req('/cart/checkout',{'email':'lab@example.invalid','street_address':'1 Lab Street','zip_code':'10000','city':'Lab','state':'CA','country':'United States',
                 'credit_card_number':'4111111111111111','credit_card_expiration_month':12,'credit_card_expiration_year':2035,'credit_card_cvv':'123'})
            ok=status==200 and 'Your order is complete!' in text
            checkout_ms=(time.monotonic()-checkout_tick)*1000
        except Exception as e:error=type(e).__name__+': '+str(e)
        emit(kind='shopping_checkout',index=i,started_ns=start,status=status,order_confirmed=ok,error=error,duration_ms=(time.monotonic()-tick)*1000,checkout_http_ms=checkout_ms if ok else None)
        time.sleep(2)

def unlisted_method(ip,calls):
    if __import__('ipaddress').ip_address(ip) not in __import__('ipaddress').ip_network('10.43.0.0/16'):raise ValueError('Target outside lab')
    sys.path.insert(0,'/tmp/gd4-s2/deps');import grpc
    method='/hipstershop.PaymentService/NotAnAllowedMethod'
    for i in range(calls):
        begin=time.time_ns();tick=time.monotonic();code='OK';error=None
        with grpc.insecure_channel(ip+':50051',options=[('grpc.enable_retries',0)]) as channel:
            try:channel.unary_unary(method,request_serializer=lambda x:x,response_deserializer=lambda x:x)(b'',timeout=3)
            except grpc.RpcError as e:code=e.code().name;error=e.details()
        emit(kind='unlisted_method',index=i,started_ns=begin,code=code,error=error,method=method,duration_ms=(time.monotonic()-tick)*1000)
        time.sleep(max(0,2-(time.monotonic()-tick)))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('kind',choices=['charge','shopping','unlisted_method']);p.add_argument('--ip',required=True);p.add_argument('--calls',type=int,default=30);p.add_argument('--persistent',action='store_true');a=p.parse_args()
    if not 1<=a.calls<=100:raise ValueError('Bounded calls 1..100 required')
    if a.kind=='charge':charge(a.ip,a.calls,a.persistent)
    elif a.kind=='shopping':shopping(a.ip,a.calls)
    else:unlisted_method(a.ip,a.calls)
