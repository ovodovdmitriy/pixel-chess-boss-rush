"""Проверка сценария failover с подменой Docker CLI."""
import os, signal, subprocess, tempfile, time
from pathlib import Path
src=Path(__file__).resolve().parents[1]/'scripts/pg-failover.sh'
mock=r'''#!/usr/bin/env python3
import os,sys,json
from pathlib import Path
state=Path(os.environ['FAKE_STATE'])
args=sys.argv[1:]
if args[0]=='kill':
    state.with_suffix('.killed').write_text('yes');print('killed');sys.exit(0)
if args[0]=='start':
    with state.open('a') as f:f.write('RESTORE\n')
    print('restored');sys.exit(0)
if args[0]=='exec':
    if 'patronictl' in args:
        print(json.dumps([{'Member':'pg1','Role':'Leader','State':'running'},{'Member':'pg2','Role':'Sync Standby','State':'streaming'},{'Member':'pg3','Role':'Replica','State':'streaming'}]));sys.exit(0)
    if 'chesssite-backup-1' in args:
        sql=args[-1]
        if 'SELECT host(inet_server_addr());'==sql: print('172.28.20.11');sys.exit(0)
        if 'CREATE TABLE' in sql:sys.exit(0)
        if 'EXISTS' in sql:
            if os.environ.get('FAKE_BLOCK')=='1':sys.exit(1)
            print('172.28.20.12|true');sys.exit(0)
        if 'RETURNING marker' in sql:
            print(sql.split("VALUES ('")[1].split("')")[0]);sys.exit(0)
if args[:3]==['compose','ps','-q']:
    print('mock-pg1-id');sys.exit(0)
print('unexpected',args,file=sys.stderr);sys.exit(2)
'''
with tempfile.TemporaryDirectory() as d:
 d=Path(d); docker=d/'docker';docker.write_text(mock);docker.chmod(0o755)
 for mode in ('ok','interrupt'):
    state=d/mode
    env=dict(os.environ,PATH=str(d)+':'+os.environ['PATH'],FAKE_STATE=str(state),FAKE_BLOCK='1' if mode=='interrupt' else '0')
    p=subprocess.Popen(['bash',str(src)],env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,start_new_session=True)
    if mode=='interrupt':
        until=time.monotonic()+10
        while not state.with_suffix('.killed').exists() and time.monotonic()<until:time.sleep(.03)
        assert state.with_suffix('.killed').exists(),'mock primary was not killed'
        time.sleep(.15)
        os.killpg(p.pid,signal.SIGINT)
    out,_=p.communicate(timeout=10)
    print(mode, p.returncode,out)
    assert p.returncode==(0 if mode=='ok' else 130)
    assert state.read_text().splitlines()==['RESTORE']
    assert ('PASS: new primary' in out)==(mode=='ok')
print('PASS: verifies old marker and new write, restores exactly once on success/interrupt')
