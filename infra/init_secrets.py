import os,secrets,subprocess,sys,shutil
from pathlib import Path
root=Path(os.environ.get('CHESS_SECRET_ROOT','/')); p=root/'secrets'; p.mkdir(exist_ok=True)
for name in ['pg_pw','repl_pw','app_pw','redis_pw','rabbit_pw','rabbit_cookie','jwt','admin_pw']:
    f=p/name
    if not f.exists():
        f.write_text(secrets.token_hex(32))
        f.chmod(0o444)
tls=p/'tls'; tls.mkdir(exist_ok=True)
os.chdir(tls)
def run(*args): subprocess.run(['openssl',*args],check=True)
mode=sys.argv[1] if len(sys.argv)>1 else ''
if mode not in ('','--rotate','--revoke','--replace-ca'): raise SystemExit('Unknown option')
if mode=='--replace-ca':
    for name in ['ca.key','ca.crt','server.pem','server.key','server.crt','server.csr','index.txt','index.txt.attr','serial','crlnumber','ca.crl']:
        Path(name).unlink(missing_ok=True)
    shutil.rmtree('newcerts',ignore_errors=True)
if not Path('ca.key').exists():
    run('req','-x509','-newkey','rsa:3072','-nodes','-days','3650','-subj','/CN=Chess Lab CA','-addext','basicConstraints=critical,CA:TRUE','-addext','keyUsage=critical,keyCertSign,cRLSign','-keyout','ca.key','-out','ca.crt')
Path('newcerts').mkdir(exist_ok=True)
for name,value in [('index.txt',''),('serial','1000\n'),('crlnumber','1000\n')]:
    if not Path(name).exists(): Path(name).write_text(value)
Path('index.txt.attr').write_text('unique_subject = no\n')
Path('ca.cnf').write_text("""[ca]
default_ca = local
[local]
database = index.txt
new_certs_dir = newcerts
certificate = ca.crt
private_key = ca.key
serial = serial
crlnumber = crlnumber
default_md = sha256
default_days = 90
default_crl_days = 30
policy = policy
x509_extensions = server
unique_subject = no
[policy]
commonName = supplied
[server]
subjectAltName = DNS:localhost,DNS:chess.local,IP:127.0.0.1
extendedKeyUsage = serverAuth
keyUsage = digitalSignature,keyEncipherment
basicConstraints = CA:FALSE
""")
if mode=='--revoke' and Path('server.crt').exists():
    run('ca','-config','ca.cnf','-revoke','server.crt','-crl_reason','keyCompromise')
if mode in ('--rotate','--revoke') or not Path('server.pem').exists():
    run('req','-newkey','rsa:2048','-nodes','-subj','/CN=localhost','-keyout','server.key','-out','server.csr')
    run('ca','-batch','-config','ca.cnf','-in','server.csr','-notext','-out','server.crt')
    Path('server.pem').write_bytes(Path('server.crt').read_bytes()+Path('server.key').read_bytes())
run('ca','-config','ca.cnf','-gencrl','-out','ca.crl')
for name in ['ca.key','server.key','server.pem']: Path(name).chmod(0o600)
print('Runtime secrets and local TLS certificate ready')
for directory, names in {
    '/app-secrets':['app_pw','redis_pw','jwt'],
    '/worker-secrets':['app_pw','rabbit_pw'],
    '/db-secrets':['pg_pw','repl_pw'],
    '/bootstrap-secrets':['pg_pw','app_pw','admin_pw'],
    '/rabbit-secrets':['rabbit_pw','rabbit_cookie'],
    '/redis-secrets':['redis_pw'],
    '/backup-secrets':['app_pw'],
}.items():
    dest=root/directory.lstrip('/'); dest.mkdir(exist_ok=True)
    for name in names:
        target=dest/name
        data=(p/name).read_bytes()
        if not target.exists() or target.read_bytes()!=data:
            temporary=target.with_suffix('.tmp'); temporary.write_bytes(data); temporary.chmod(0o444); temporary.replace(target)
dest=root/'edge-secrets/tls'; dest.mkdir(parents=True,exist_ok=True)
for name in ['server.pem','ca.crt','ca.crl']:
    target=dest/name
    data=(tls/name).read_bytes()
    if not target.exists() or target.read_bytes()!=data:
        temporary=target.with_suffix('.tmp'); temporary.write_bytes(data); temporary.chmod(0o600 if name=='server.pem' else 0o444); temporary.replace(target)
