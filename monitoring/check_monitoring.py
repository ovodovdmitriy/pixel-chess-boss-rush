"""Проверка целей Prometheus и соединений экспортёров."""
import json,sys,time,urllib.request,urllib.parse,urllib.error
from metrics_gateway import TARGETS
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
expected=set(TARGETS)|{'backup','logstash','filebeat','kibana','notifier','monitor-ui','prometheus:9090','alertmanager:9093'}
checks={'pg_up':3,'redis_up':1,'nginx_up':2,'chess_kibana_healthy':1}
limit=float(sys.argv[1]) if len(sys.argv)>1 else 45
deadline=time.monotonic()+limit
def fetch(path):
    remaining=deadline-time.monotonic()
    if remaining<=0: raise TimeoutError('monitoring check deadline reached')
    with opener.open('http://prometheus:9090'+path,timeout=min(5,remaining)) as r:
        return json.load(r)['data']
def query(expr):
    return fetch('/api/v1/query?'+urllib.parse.urlencode({'query':expr}))['result']
def diagnose(names):
    ordered=sorted(names,key=lambda n:(not(n.startswith("pg") or n.startswith("patroni")),n))
    for name in ordered[:6]:
        url=TARGETS.get(name)
        if not url: continue
        try:
            with opener.open(url,timeout=3) as r:
                body=r.read(1024*1024)
                value=[x for x in body.decode(errors='replace').splitlines() if x.startswith('pg_up ')]
                print(f'DIRECT {name}: HTTP {r.status} '+(' '.join(value) if value else ''))
        except Exception as exc:
            print(f'DIRECT {name}: {type(exc).__name__}: {exc}')
        if name.startswith('pg') or name.startswith('patroni'):
            num=name.removeprefix('patroni').removeprefix('pg')
            print(f'  check: docker compose logs --tail=80 pg{num} pg-exporter{num}')
missing=set();unhealthy=[];errors=[]
while time.monotonic()<deadline:
    try:
        targets=fetch('/api/v1/targets')['activeTargets']
        instances={t['labels']['instance'] for t in targets if t['health']=='up'}
        missing=expected-instances
        unhealthy=[(t['labels']['instance'],t['lastError']) for t in targets if t['health']!='up']
        errors=[]
        details={}
        for expr,n in checks.items():
            results=query(expr)
            values={row['metric'].get('instance','?'):float(row['value'][1]) for row in results}
            details[expr]=values
            if len(results)<n or any(v!=1 for v in values.values()): errors.append(expr)
        app=query('chess_http_requests_total{job="backend"}')
        if not app: errors.append('chess_http_requests_total')
        if not missing and not unhealthy and not errors:
            for t in sorted(targets,key=lambda t:t['labels']['instance']):
                print(t['labels']['job'],t['labels']['instance'],t['health'])
            for expr,values in details.items(): print(expr,'OK',values)
            print(f'PASS: {len(targets)} targets and exporter connections')
            sys.exit(0)
        print(f'Waiting: missing={sorted(missing)}, unhealthy={unhealthy}, metrics={errors}',flush=True)
        for expr in errors:
            if expr in details: print(expr,details[expr],flush=True)
    except Exception as exc: print('Waiting:',exc,flush=True)
    remaining=deadline-time.monotonic()
    if remaining>0: time.sleep(min(5,remaining))
diagnose(missing|{name for name,_ in unhealthy})
sys.exit('FAIL: targets/exporter connections not all healthy. Do not ignore a missing PostgreSQL node.')
