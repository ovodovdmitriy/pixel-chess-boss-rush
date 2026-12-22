"""Read-only, fixed-target Prometheus proxy; no arbitrary destination parameter."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import urllib.request, json
from pathlib import Path
from urllib.parse import urlparse
# Only exact names and paths can be requested; gateways do not forward general HTTP.
TARGETS={
 'node':'http://node-exporter:9100/metrics',
 'main1':'http://172.28.12.11:9108/metrics','main2':'http://172.28.12.12:9108/metrics',
 'fw1':'http://172.28.12.11:9109/metrics','fw2':'http://172.28.12.12:9109/metrics',
 'engine':'http://172.28.14.2:9108/metrics','worker':'http://worker:9108/metrics',
 'waf':'http://waf:9108/metrics','redis':'http://redis-exporter:9121/metrics',
 'edge':'http://edge:9101/metrics','app-proxy':'http://172.28.12.2:9101/metrics','data-proxy':'http://172.28.13.2:9101/metrics',
 'frontend':'http://frontend-exporter:9113/metrics','modsecurity':'http://modsecurity-exporter:9113/metrics',
 'elasticsearch':'http://elasticsearch-exporter:9114/metrics',
 'grafana':'http://grafana:3000/metrics',
}
for i in range(1,4):
 TARGETS['pg'+str(i)]=f'http://pg-exporter{i}:9187/metrics'
 TARGETS['patroni'+str(i)]=f'http://172.28.20.{10+i}:8008/metrics'
 TARGETS['etcd'+str(i)]=f'http://etcd{i}:2379/metrics'
 TARGETS['rabbit'+str(i)]=f'http://rabbit{i}:15692/metrics'
OPENER=urllib.request.build_opener(urllib.request.ProxyHandler({}))
def fetch(url):
    with OPENER.open(url,timeout=4) as response:
        return response.read(16*1024*1024),response.headers.get('Content-Type','text/plain; version=0.0.4')
def json_data(url): return json.loads(fetch(url)[0])
def special(name):
    if name=='backup':
        files=list(Path('/backups').glob('chess-*.dump'))
        newest=max((p.stat().st_mtime for p in files),default=0)
        return f'chess_backup_files {len(files)}\nchess_backup_last_success_timestamp_seconds {newest}\n'
    if name=='logstash':
        data=json_data('http://logstash:9600/_node/stats/events')['events']
        return '\n'.join(f'chess_logstash_events_{key}_total {int(data.get(key,0))}' for key in ('in','filtered','out'))+'\n'
    if name=='filebeat':
        data=json_data('http://filebeat:5066/stats')
        output=data.get('libbeat',{}).get('output',{}).get('events',{})
        return f'chess_filebeat_events_acked_total {int(output.get("acked",0))}\nchess_filebeat_events_failed_total {int(output.get("failed",0))}\n'
    if name=='kibana':
        data=json_data('http://kibana:5601/api/status')
        level=data.get('status',{}).get('overall',{}).get('level','unknown')
        return f'chess_kibana_healthy {int(level=="available")}\n'
    if name=='monitor-ui':
        data=fetch('http://172.28.23.20:8081/stub_status')[0].decode().splitlines()
        active=int(data[0].split()[-1]); accepts,handled,requests=map(int,data[2].split())
        return f'chess_monitor_ui_connections {active}\nchess_monitor_ui_requests_total {requests}\n'
    if name=='notifier': return fetch('http://notifier:8080/metrics')[0].decode()
    raise KeyError(name)
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path=urlparse(self.path)
        if path.query or not path.path.startswith('/metrics/'):
            self.send_error(404);return
        name=path.path.split('/')[-1]
        if path.path!='/metrics/'+name: self.send_error(404);return
        try:
            if name in TARGETS: data,ctype=fetch(TARGETS[name])
            else: data=special(name).encode();ctype='text/plain; version=0.0.4'
        except KeyError: self.send_error(404);return
        except Exception as exc:
            self.send_error(503,'Scrape failed');return
        self.send_response(200);self.send_header('Content-Type',ctype)
        self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
    def log_message(self,*args): pass
class MetricsServer(ThreadingHTTPServer):
    request_queue_size=128

if __name__=='__main__':
    print('Metrics gateway: fixed-target allowlist active',flush=True)
    MetricsServer(('172.28.23.2',9115),Handler).serve_forever()
