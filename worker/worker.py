import json, time, threading, random, os
from pathlib import Path
import pika, psycopg2
from prometheus_client import Counter,start_http_server
PUBLISHED=Counter("chess_events_published_total","Confirmed published events")
CONSUMED=Counter("chess_events_consumed_total","Acknowledged events")
RECONNECT=Counter("chess_worker_reconnects_total","Worker errors",["side"])
from psycopg2.extras import Json
def secret(n): return Path('/run/chess-secrets',n).read_text().strip()
def db():
    return psycopg2.connect(host='data-proxy',dbname='chess',user='chess',password=secret('app_pw'),connect_timeout=3)
def broker():
    hosts=['rabbit1','rabbit2','rabbit3']; random.shuffle(hosts)
    return pika.BlockingConnection([pika.ConnectionParameters(h,credentials=pika.PlainCredentials('chess',secret('rabbit_pw')),socket_timeout=3,blocked_connection_timeout=5,heartbeat=15) for h in hosts])
def channel(conn):
    ch=conn.channel()
    ch.queue_declare(queue='chess_events',durable=True,arguments={'x-queue-type':'quorum','x-quorum-initial-group-size':3})
    return ch
def publish():
    while True:
        conn=None
        pg=None
        try:
            conn=broker(); ch=channel(conn); ch.confirm_delivery(); pg=db()
            while True:
                with pg:
                    with pg.cursor() as c:
                        c.execute('SELECT id,event FROM outbox ORDER BY created_at LIMIT 1 FOR UPDATE SKIP LOCKED')
                        row=c.fetchone()
                        if row:
                            ch.basic_publish(exchange='',routing_key='chess_events',body=json.dumps(row[1]),
                                             properties=pika.BasicProperties(delivery_mode=2,message_id=str(row[0])),mandatory=True)
                            c.execute('DELETE FROM outbox WHERE id=%s',(row[0],))
                            PUBLISHED.inc(); print('published',row[0],flush=True)
                conn.sleep(.15 if row else .5)
        except Exception as e:
            RECONNECT.labels('publisher').inc(); print('publisher reconnect:',type(e).__name__,flush=True); time.sleep(2)
        finally:
            if pg: pg.close()
            if conn and conn.is_open:
                try: conn.close()
                except Exception: pass
def consume():
    while True:
        conn=None; pg=None
        try:
            conn=broker(); ch=channel(conn); pg=db(); ch.basic_qos(prefetch_count=1)
            def handle(ch,method,properties,body):
                try:
                    event=json.loads(body)
                    with pg:
                        with pg.cursor() as c:
                            c.execute('INSERT INTO processed_events(id,event) VALUES(%s,%s) ON CONFLICT DO NOTHING',(event['id'],Json(event)))
                    ch.basic_ack(method.delivery_tag); CONSUMED.inc(); print('consumed',event['type'],event['id'],flush=True)
                except (ValueError,KeyError): ch.basic_nack(method.delivery_tag,requeue=False)
                except Exception: raise
            ch.basic_consume('chess_events',handle); ch.start_consuming()
        except Exception as e:
            RECONNECT.labels('consumer').inc(); print('consumer reconnect:',type(e).__name__,flush=True); time.sleep(2)
        finally:
            if pg: pg.close()
            if conn and conn.is_open:
                try: conn.close()
                except Exception: pass
if __name__=='__main__':
    start_http_server(9108)
    threading.Thread(target=publish,daemon=True).start()
    consume()
