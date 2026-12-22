"""Wait for Elasticsearch/Kibana, configure retention + Discover data views."""
import urllib.request,urllib.error,time,json
from datetime import datetime,timezone
OPENER=urllib.request.build_opener(urllib.request.ProxyHandler({}))
def request(method,url,body=None):
    req=urllib.request.Request(url,method=method,headers={'Content-Type':'application/json','kbn-xsrf':'true'},data=json.dumps(body).encode() if body is not None else None)
    with OPENER.open(req,timeout=10) as r: return json.load(r)
def until(url):
    for _ in range(180):
        try: return request('GET',url)
        except Exception: time.sleep(3)
    raise RuntimeError('Service unavailable: '+url)
E='http://elasticsearch:9200';K='http://kibana:5601'
until(E+'/_cluster/health')
request('PUT',E+'/_ilm/policy/chess-retention',{'policy':{'phases':{'delete':{'min_age':'7d','actions':{'delete':{}}}}}})
for name in ('logs','alerts'):
    request('PUT',E+'/_index_template/chess-'+name,{'index_patterns':['chess-'+name+'-*'],'template':{'settings':{'number_of_shards':1,'number_of_replicas':0,'index.lifecycle.name':'chess-retention'},'mappings':{'properties':{'@timestamp':{'type':'date'},'service':{'properties':{'name':{'type':'keyword'}}},'severity':{'type':'keyword'},'alert_rule':{'type':'keyword'},'message':{'type':'text'},'event':{'properties':{'id':{'type':'keyword'}}}}}}})
    # Empty indices make Discover available immediately, even before the first log.
    index='chess-'+name+'-'+datetime.now(timezone.utc).strftime('%Y.%m.%d')
    try: request('PUT',E+'/'+index,{})
    except urllib.error.HTTPError as e:
        if e.code!=400 or 'resource_already_exists_exception' not in e.read().decode(): raise
until(K+'/api/status')
for name in ('logs','alerts'):
    try: request('POST',K+'/api/data_views/data_view',{'data_view':{'id':'chess-'+name,'title':'chess-'+name+'-*','name':'Chess '+name,'timeFieldName':'@timestamp','allowNoIndex':True},'override':True})
    except urllib.error.HTTPError as e:
        if e.code!=409: raise
print('ELK lifecycle policies, index templates and Kibana data views ready')
