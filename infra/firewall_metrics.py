"""Read-only iptables counters served only on a dedicated port."""
import os,subprocess,re
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
def metrics():
    output=subprocess.check_output(['iptables','-nvxL'],text=True,timeout=3)
    policy=re.compile(r'^Chain (\w+) \(policy (\w+) (\d+) packets, (\d+) bytes\)')
    lines=['# TYPE chess_firewall_policy_dropped_packets_total counter','# TYPE chess_firewall_rule_packets_total counter']
    chain=None; index=0
    for line in output.splitlines():
        p=policy.match(line)
        if p:
            chain=p[1];index=0
            if p[2]=='DROP': lines.append(f'chess_firewall_policy_dropped_packets_total{{chain="{chain}"}} {p[3]}')
        else:
            fields=line.split()
            if chain and len(fields)>3 and fields[0].isdigit():
                index+=1
                lines.append(f'chess_firewall_rule_packets_total{{chain="{chain}",rule="{index}",target="{fields[2]}"}} {fields[0]}')
    return ('\n'.join(lines)+'\n').encode()
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path!='/metrics': self.send_error(404);return
        try: data=metrics()
        except Exception: self.send_error(503);return
        self.send_response(200);self.send_header('Content-Type','text/plain; version=0.0.4');self.end_headers();self.wfile.write(data)
    def log_message(self,*args): pass
if __name__=='__main__': ThreadingHTTPServer((os.environ['CHESS_FW_METRICS_BIND'],9109),Handler).serve_forever()
