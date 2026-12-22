#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose ps -a pg1 pg2 pg3 data-proxy pg-exporter1 pg-exporter2 pg-exporter3
for n in pg1 pg2 pg3; do
 if timeout -k 1s 25s docker compose exec -T "$n" patronictl -c /tmp/patroni.yml list; then break; fi
done
echo 'PostgreSQL reachability (inside each container):'
for n in pg1 pg2 pg3; do
 echo "--- $n ---"
 timeout -k 1s 25s docker compose exec -T "$n" pg_isready -h 127.0.0.1 -U postgres -t 3 || true
done
echo 'Recent PostgreSQL and exporter errors:'
docker compose logs --tail=30 pg1 pg2 pg3 pg-exporter1 pg-exporter2 pg-exporter3
