#!/bin/sh
# На время проверки HTTP 503 ModSecurity останавливается.
set -eu
cd "$(dirname "$0")/.."
waf_id=$(docker compose ps -q waf)
[ -n "$waf_id" ] || { echo 'FAIL: WAF not running'; exit 1; }
log_id=$(docker inspect --format '{{.Id}}' "$waf_id")
if ! docker compose exec -T filebeat sh -c 'test -r "/var/lib/docker/containers/$1/$1-json.log"' sh "$log_id"; then
 echo 'FAIL: Filebeat cannot see WAF JSON log. Do not trigger an outage before fixing ingestion.'
 bash scripts/diagnose-siem.sh || true
 exit 1
fi
echo 'Sending SQL injection detection test, then briefly stopping ModSecurity.'
start=$(date -u +%s)
start_iso=$(date -u +%Y-%m-%dT%H:%M:%SZ)
probe(){
 docker compose --profile test run --rm --no-deps waf-probe -ksS --max-time 35 -o /dev/null -w '%{http_code}' "$1"
}
code=$(probe 'https://edge:8443/api/hello?q=1%27%20OR%20%271%27%3D%271')
if [ "$code" = 429 ]; then
 echo 'Previous WAF tests exhausted the quota; waiting for the rolling window.'
 sleep 61
 start=$(date -u +%s); start_iso=$(date -u +%Y-%m-%dT%H:%M:%SZ)
 code=$(probe 'https://edge:8443/api/hello?q=1%27%20OR%20%271%27%3D%271')
fi
echo "Injection: HTTP $code (expected 403)"
test "$code" = 403
mod_id=$(docker compose ps -q modsecurity)
[ -n "$mod_id" ] || { echo 'FAIL: ModSecurity not running'; exit 1; }
restore(){ if ! timeout -k 2s 20s docker start "$mod_id" >/dev/null; then echo 'WARNING: restore ModSecurity manually: docker compose start modsecurity' >&2; return 1; fi; }
trap restore EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
docker compose stop modsecurity
code=$(probe 'https://edge:8443/api/hello')
echo "Upstream failure: HTTP $code (expected 503)"
restore
trap - EXIT INT TERM
test "$code" = 503
echo 'Raw event presence (separate from SIEM delivery):'
if docker compose logs --since "$start_iso" --no-log-prefix waf 2>&1 | grep -q 'service_failure status=503'; then
 echo 'WAF: confirmed 503 log'
else echo 'WARNING: WAF 503 signature not found in container stdout'; fi
if docker compose logs --since "$start_iso" --no-log-prefix modsecurity 2>&1 | grep -q '\[id "100010"\]'; then
 echo 'ModSecurity: confirmed SQLi signature in stdout/stderr'
else echo 'ModSecurity: signature may be in audit file; check the ModSecurity audit log'; fi
if ! docker compose exec -T -e SIEM_WAIT_SECONDS="${SIEM_WAIT_SECONDS:-75}" notifier python -u - "$start" < monitoring/check_notifications.py; then
 echo 'SIEM delivery failed; collecting diagnostic counters.'
 bash scripts/diagnose-siem.sh || true
 exit 1
fi
docker compose exec -T metrics-gateway python -u /app/check_logs.py
