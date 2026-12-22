"""Wait for actual new notifications, bounded and with progress."""
import sqlite3,sys,time,os
from datetime import datetime
from notifier import DB
start=float(sys.argv[1])
expected=set(sys.argv[2:]) or {'SEC-001-WAF-Injection','OPS-001-UpstreamFailure'}
limit=float(os.getenv('SIEM_WAIT_SECONDS','75'))
deadline=time.monotonic()+limit
found={}
while time.monotonic()<deadline:
    try:
        with sqlite3.connect(DB,timeout=3) as c:
            rows=c.execute('SELECT created,severity,rule,service,status FROM notifications WHERE status="firing"').fetchall()
        found={}
        for created,severity,rule,service,status in rows:
            try: stamp=datetime.fromisoformat(created.replace('Z','+00:00')).timestamp()
            except ValueError: continue
            if rule in expected and stamp>=start:
                found[rule]=(created,severity,rule,service,status)
        if expected<=set(found):
            for rule in sorted(found): print(*found[rule])
            print('PASS: new notifications delivered')
            sys.exit(0)
        print(f'Waiting for SIEM: received={sorted(found)}, missing={sorted(expected-set(found))}, remaining={max(0,int(deadline-time.monotonic()))}s',flush=True)
    except sqlite3.Error as e: print('Notifier DB:',e,flush=True)
    time.sleep(min(5,max(0,deadline-time.monotonic())))
sys.exit('FAIL: no fresh notifications: '+str(sorted(expected-set(found))))
