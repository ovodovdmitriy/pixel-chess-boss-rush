#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
docker compose --profile test run --rm --no-deps probe -fsS --max-time 5 http://app-proxy:8080/api/hello
echo 'Direct backend must be denied:'
if docker compose --profile test run --rm --no-deps probe -fsS --max-time 3 http://fw1:8000/hello; then echo 'FAIL: direct request allowed'; exit 1; fi
restore(){
 for n in fw1 fw2; do docker compose exec -T "$n" iptables -D INPUT -s 172.28.12.2 -p tcp --dport 8000 -j DROP >/dev/null 2>&1 || true; done
}
trap restore EXIT INT TERM
for n in fw1 fw2; do docker compose exec -T "$n" iptables -I INPUT 1 -s 172.28.12.2 -p tcp --dport 8000 -j DROP; done
sleep 9
echo 'Both legitimate paths blocked; expect HTTP 503'
code=$(docker compose --profile test run --rm --no-deps probe -sS --max-time 12 -o /dev/null -w '%{http_code}' http://app-proxy:8080/api/hello)
[ "$code" = 503 ] || { echo "FAIL: $code"; exit 1; }
for n in fw1 fw2; do docker compose exec -T "$n" iptables -nvL INPUT; done
restore; trap - EXIT INT TERM
sleep 5
docker compose --profile test run --rm --no-deps probe -fsS --max-time 5 http://app-proxy:8080/api/hello
echo 'PASS: accepted, denied, legitimate path broken and restored'
