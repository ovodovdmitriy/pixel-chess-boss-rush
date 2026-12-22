"""Read-only pipeline counters and ES alert counts; no synthetic events."""
import json,urllib.request,urllib.error,sys
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
def fetch(url,body=None):
    req=urllib.request.Request(url,data=json.dumps(body).encode() if body is not None else None,headers={'Content-Type':'application/json'})
    with opener.open(req,timeout=6) as r:return json.load(r)
def run():
    for name,url,extract in [
      ('Filebeat','http://filebeat:5066/stats',lambda x:{
          'harvester':x.get('filebeat',{}).get('harvester',{}),
          'events':x.get('filebeat',{}).get('events',{}),
          'published':x.get('libbeat',{}).get('pipeline',{}).get('events',{}),
          'output':x.get('libbeat',{}).get('output',{}).get('events',{})}),
      ('Logstash','http://logstash:9600/_node/stats/pipelines',lambda x:{
          k:{'events':v.get('events',{}),'plugins':{category:[{'name':p.get('name'),'events':p.get('events',{})} for p in v.get('plugins',{}).get(category,[])] for category in ('inputs','filters','outputs')}} for k,v in x.get('pipelines',{}).items()}),
      ('Elasticsearch logs','http://elasticsearch:9200/chess-logs-*/_search',lambda x:x.get('aggregations',{})),
      ('Elasticsearch alerts','http://elasticsearch:9200/chess-alerts-*/_search',lambda x:x.get('aggregations',{})),
      ('Notifier','http://notifier:8080/events',lambda x:[{k:v.get(k) for k in ('created','rule','severity','service','status')} for v in x[:10]])
    ]:
        body=None
        if name.startswith('Elasticsearch'):
            field='service.name' if name.endswith('logs') else 'alert_rule'
            body={'size':0,'aggs':{'counts':{'terms':{'field':field,'size':100}}}}
        try: print(name+':',json.dumps(extract(fetch(url,body)),ensure_ascii=False),flush=True)
        except Exception as exc: print(name+': ERROR',str(exc),flush=True)
if __name__=='__main__':run()
