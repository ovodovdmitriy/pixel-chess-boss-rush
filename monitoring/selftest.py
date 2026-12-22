"""Offline smoke tests of the new Python monitoring components; no Docker required."""
import json, tempfile,threading,urllib.request,urllib.error,sys
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import metrics_gateway as gateway
import notifier
def server(handler):
    s=ThreadingHTTPServer(('127.0.0.1',0),handler)
    threading.Thread(target=s.serve_forever,daemon=True).start()
    return s,'http://127.0.0.1:'+str(s.server_port)
def get(url): return urllib.request.urlopen(url,timeout=5).read()
def post(url,data):
    r=urllib.request.Request(url,data=json.dumps(data).encode(),headers={'Content-Type':'application/json'})
    return json.loads(urllib.request.urlopen(r,timeout=5).read())
def expected_error(url,status):
    try: get(url)
    except urllib.error.HTTPError as e: assert e.code==status,(e.code,status)
    else: raise AssertionError('Expected HTTP error '+url)
class Fixture(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200);self.send_header('Content-Type','text/plain; version=0.0.4');self.end_headers();self.wfile.write(b'demo_metric 42\n')
    def log_message(self,*a): pass
with tempfile.TemporaryDirectory() as d:
    notifier.DB=str(Path(d,'events.sqlite'));notifier.init()
    n,nu=server(notifier.Handler)
    g,gu=server(gateway.Handler)
    f,fu=server(Fixture)
    try:
        gateway.TARGETS['test']=fu+'/metrics'
        assert get(gu+'/metrics/test')==b'demo_metric 42\n'
        expected_error(gu+'/metrics/unknown',404)
        expected_error(gu+'/metrics/test?url=http://localhost',404)
        expected_error(gu+'/http://localhost',404)
        event={'id':'one','severity':'warning','rule':'SEC-001-WAF-Injection','service':'modsecurity','status':'firing'}
        assert post(nu+'/events',event)['ok']
        assert post(nu+'/events',event)['ok']
        alert={'alerts':[{'fingerprint':'abc','startsAt':'2026-01-01T00:00:00Z','status':'firing','labels':{'alertname':'ChessComponentUnavailable','instance':'main1','severity':'critical'},'annotations':{'summary':'unavailable'}}]}
        assert post(nu+'/prometheus',alert)['ok']
        assert post(nu+'/prometheus',alert)['ok']
        events=json.loads(get(nu+'/events'))
        assert len(events)==2 and {e['severity'] for e in events}=={'critical','warning'},events
        assert b'chess_notifications_stored{severity="warning"} 1' in get(nu+'/metrics')
        print('PASS: metric proxy, allowlist, webhook receiver, alert delivery, persistent deduplication')
    finally:
        for s in (n,g,f):s.shutdown();s.server_close()
