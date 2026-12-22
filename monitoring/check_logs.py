import json,urllib.request,urllib.error
from metrics_gateway import OPENER
body={'size':0,'aggs':{'components':{'terms':{'field':'service.name','size':100}}}}
req=urllib.request.Request('http://elasticsearch:9200/chess-logs-*/_search',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'})
with OPENER.open(req,timeout=20) as r: data=json.load(r)
buckets=data['aggregations']['components']['buckets']
for b in buckets: print(b['key'],b['doc_count'])
print('Total components with collected logs:',len(buckets))
if not buckets: raise SystemExit('FAIL: no collected logs')
