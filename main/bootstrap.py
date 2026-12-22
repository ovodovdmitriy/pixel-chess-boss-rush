from pathlib import Path
import time, psycopg2
from psycopg2 import sql
from auth import hash_password
def secret(n): return Path('/run/chess-secrets',n).read_text().strip()
for attempt in range(120):
    try:
        conn=psycopg2.connect(host='data-proxy',port=5432,user='postgres',password=secret('pg_pw'),dbname='postgres',connect_timeout=3)
        break
    except psycopg2.Error: time.sleep(2)
else: raise SystemExit('Primary unavailable')
conn.autocommit=True
with conn.cursor() as c:
    c.execute("SELECT 1 FROM pg_roles WHERE rolname='chess'")
    if not c.fetchone(): c.execute(sql.SQL("CREATE ROLE chess LOGIN PASSWORD {}").format(sql.Literal(secret('app_pw'))))
    c.execute("SELECT 1 FROM pg_database WHERE datname='chess'")
    if not c.fetchone(): c.execute("CREATE DATABASE chess OWNER chess")
conn.close()
with psycopg2.connect(host='data-proxy',user='chess',password=secret('app_pw'),dbname='chess') as conn:
    with conn.cursor() as c:
        c.execute(Path('/schema/init.sql').read_text())
        c.execute("INSERT INTO users(username,password_hash,role) VALUES('admin',%s,'admin') ON CONFLICT(username) DO NOTHING",(hash_password(secret('admin_pw')),))
print('Schema and administrator ready')
