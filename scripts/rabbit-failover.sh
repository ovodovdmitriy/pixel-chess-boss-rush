#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
dead="${1:-}"
case "$dead" in rabbit1|rabbit2|rabbit3) ;; *) echo 'Usage: scripts/rabbit-failover.sh rabbitN (current queue leader)'; exit 1;; esac
survivor=rabbit1
[ "$dead" != rabbit1 ] || survivor=rabbit2
docker compose exec -T "$survivor" rabbitmq-queues quorum_status chess_events
echo "Stopping queue consumer and publishing one durable confirmed message before SIGKILL."
docker compose stop worker
restore(){ docker compose start "$dead" >/dev/null || true; docker start "$(docker compose ps -aq worker)" >/dev/null || true; }
trap restore EXIT INT TERM
eid=$(docker compose run --rm --no-deps --entrypoint python worker -c 'import uuid,json,pika; from worker import broker,channel; c=broker(); ch=channel(c); ch.confirm_delivery(); i=str(uuid.uuid4()); ch.basic_publish("", "chess_events", json.dumps({"id":i,"type":"failover_demo","payload":{}}),mandatory=True,properties=pika.BasicProperties(delivery_mode=2,message_id=i)); print(i); c.close()' | tail -n 1)
echo "Confirmed message: $eid"
docker compose kill -s SIGKILL "$dead"
begin=$(date +%s)
docker start "$(docker compose ps -aq worker)" >/dev/null
for i in $(seq 1 45); do
 if docker compose exec -T backup sh -c 'export PGPASSWORD="$(cat /run/chess-secrets/app_pw)" PGHOST=data-proxy PGUSER=chess PGDATABASE=chess; psql -Atc "$1"' sh "SELECT id FROM processed_events WHERE id='$eid';" 2>/dev/null | grep -qx "$eid"; then
   docker compose exec -T "$survivor" rabbitmq-queues quorum_status chess_events
   echo "PASS: confirmed message survived broker failure; consumed in $(( $(date +%s) - begin )) sec"; restore; trap - EXIT INT TERM; exit 0
 fi
 sleep 2
done
echo 'FAIL: message was not processed'; exit 1
