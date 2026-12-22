import json,time,urllib.request,base64
from worker import secret,broker,channel
auth='Basic '+base64.b64encode(('chess:'+secret('rabbit_pw')).encode()).decode()
def get(path):
    req=urllib.request.Request('http://rabbit1:15672/api/'+path,headers={'Authorization':auth})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=5) as r: return json.load(r)
for i in range(90):
    try:
        nodes=get('nodes')
        if {n['name'] for n in nodes if n.get('running')}!={'rabbit@rabbit1','rabbit@rabbit2','rabbit@rabbit3'}: raise RuntimeError('Waiting for three running nodes')
        c=broker();channel(c);c.close()
        q=get('queues/%2F/chess_events')
        if q.get('type')!='quorum' or ('members' in q and len(q['members'])!=3): raise RuntimeError('Queue must have 3 members')
        print('RabbitMQ cluster and quorum queue ready');break
    except Exception as e:
        print(type(e).__name__,str(e),flush=True);time.sleep(2)
else: raise SystemExit('RabbitMQ cluster did not converge')
