"""Local webhook receiver: persistent deduplicated JSON notification feed."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from datetime import datetime,timezone
import json,sqlite3,hashlib
DB='/alerts/notifications.sqlite'
def init():
    Path(DB).parent.mkdir(exist_ok=True)
    with sqlite3.connect(DB) as c:
        c.execute('CREATE TABLE IF NOT EXISTS notifications(id TEXT PRIMARY KEY, created TEXT, severity TEXT, rule TEXT, service TEXT, status TEXT, description TEXT)')
def save(item):
    # Only structured fields, not complete request bodies or credentials.
    fields=[str(item.get(k,''))[:512] for k in ('id','created','severity','rule','service','status','description')]
    fields[0]=fields[0] or hashlib.sha256(json.dumps(fields).encode()).hexdigest()
    fields[1]=fields[1] or datetime.now(timezone.utc).isoformat()
    if fields[2] not in ('critical','warning','info'): fields[2]='info'
    with sqlite3.connect(DB,timeout=10) as c:
        result=c.execute('INSERT OR IGNORE INTO notifications VALUES(?,?,?,?,?,?,?)',fields)
        c.execute("DELETE FROM notifications WHERE datetime(created) < datetime('now','-7 days')")
        if result.rowcount:
            print(json.dumps({'notification':fields[3],'severity':fields[2],'service':fields[4],'status':fields[5]},ensure_ascii=False),flush=True)
def prometheus_alerts(payload):
    for alert in payload.get('alerts',[]):
        labels=alert.get('labels',{});annotations=alert.get('annotations',{})
        ident=hashlib.sha256((alert.get('fingerprint','')+alert.get('startsAt','')+alert.get('status','')).encode()).hexdigest()
        save({'id':ident,'created':datetime.now(timezone.utc).isoformat(),'severity':labels.get('severity','warning'),
              'rule':labels.get('alertname','Prometheus'),'service':labels.get('instance',labels.get('job','')),
              'status':alert.get('status','firing'),'description':annotations.get('summary','')})
class Handler(BaseHTTPRequestHandler):
    def respond(self,status,data,ctype='application/json'):
        if not isinstance(data,bytes): data=json.dumps(data,ensure_ascii=False).encode()
        self.send_response(status);self.send_header('Content-Type',ctype);self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
    def do_POST(self):
        if self.path not in ('/events','/prometheus'): self.send_error(404);return
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=65536: self.send_error(413);return
            payload=json.loads(self.rfile.read(size))
            if self.path=='/events': save(payload)
            else: prometheus_alerts(payload)
            self.respond(200,{'ok':True})
        except (ValueError,TypeError,AttributeError): self.send_error(400)
        except Exception: self.send_error(503)
    def do_GET(self):
        if self.path=='/health': self.respond(200,{'ok':True});return
        with sqlite3.connect(DB) as c:
            c.row_factory=sqlite3.Row
            if self.path=='/events':
                data=[dict(r) for r in c.execute('SELECT * FROM notifications ORDER BY created DESC LIMIT 100')]
                self.respond(200,data);return
            if self.path=='/metrics':
                rows=c.execute('SELECT severity,count(*) FROM notifications GROUP BY severity').fetchall()
                data='\n'.join(f'chess_notifications_stored{{severity="{s}"}} {n}' for s,n in rows)+'\n'
                self.respond(200,data.encode(),'text/plain; version=0.0.4');return
        self.send_error(404)
    def log_message(self,*args): pass
if __name__=='__main__':
    init();print('Notification receiver ready',flush=True)
    ThreadingHTTPServer(('0.0.0.0',8080),Handler).serve_forever()
