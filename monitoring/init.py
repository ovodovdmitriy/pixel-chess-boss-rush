"""One-time monitoring credentials, generated into separate volumes."""
import secrets,subprocess,json
from pathlib import Path
def ensure(directory,name):
    folder=Path(directory); folder.mkdir(exist_ok=True,parents=True)
    file=folder/name
    if not file.exists():
        file.write_text(secrets.token_hex(24))
        file.chmod(0o444)
    return file.read_text().strip()
def write(directory,name,data):
    p=Path(directory,name)
    if not p.exists() or p.read_text()!=data:
        t=p.with_suffix('.tmp');t.write_text(data);t.chmod(0o444);t.replace(p)
ensure('/grafana-secrets','admin_password')
pw=ensure('/monitor-auth','password')
hashed=subprocess.check_output(['openssl','passwd','-apr1','-stdin'],input=(pw+'\n').encode()).decode().strip()
# NGINX accepts Apache MD5 password hashes; password generated with high entropy.
write('/monitor-auth','htpasswd','monitor:'+hashed+'\n')
ensure('/monitor-pg','password')
redis_pw=Path('/redis-secrets/redis_pw').read_text().strip()
Path('/monitor-redis').mkdir(exist_ok=True)
write('/monitor-redis','passwords.json',json.dumps({'redis://redis:6379':redis_pw}))
print('Monitoring credentials ready (not printed)')
