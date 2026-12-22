#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
limit="${PG_FAILOVER_TIMEOUT:-90}"
[[ "$limit" =~ ^[0-9]+$ ]] && (( limit >= 15 && limit <= 300 )) || {
  echo 'PG_FAILOVER_TIMEOUT must be 15..300 seconds' >&2; exit 2;
}
sql(){
  timeout -k 2s 25s docker exec chesssite-backup-1 sh -c '
    export PGPASSWORD="$(cat /run/chess-secrets/app_pw)" PGHOST=data-proxy PGUSER=chess PGDATABASE=chess PGCONNECT_TIMEOUT=3
    exec timeout -k 1s 8s psql -X -v ON_ERROR_STOP=1 -Atq -c "$1"
  ' sh "$1"
}
cluster(){
  local node data
  for node in pg1 pg2 pg3; do
    if data=$(timeout -k 1s 25s docker exec "chesssite-${node}-1" patronictl -c /tmp/patroni.yml list -f json 2>/dev/null) &&
       python3 -c 'import json,sys; assert isinstance(json.load(sys.stdin),list)' <<<"$data" 2>/dev/null; then
      printf '%s\n' "$data"; return 0
    fi
  done
  return 1
}
# Перед отключением лидера проверяем обе реплики и синхронный standby.
if ! topology=$(cluster); then echo 'FAIL: Patroni cluster unreachable. Do not kill another database.' >&2; exit 1; fi
printf '%s\n' "$topology"
if ! primary=$(python3 -c '
import json,sys
rows=json.load(sys.stdin)
assert {x.get("Member") for x in rows}=={"pg1","pg2","pg3"}, "three members are required"
leaders=[x for x in rows if x.get("Role")=="Leader" and x.get("State")=="running"]
sync=[x for x in rows if x.get("Role")=="Sync Standby" and x.get("State")=="streaming"]
assert len(leaders)==1 and len(sync)>=1 and all(x.get("State") in ("running","streaming") for x in rows), "wait for all members and synchronous standby"
print(leaders[0]["Member"])
' <<<"$topology"); then
  echo 'FAIL: cluster not ready for a safe single-node test. Restore replicas first.' >&2; exit 1
fi
old_address=$(sql 'SELECT host(inet_server_addr());')
case "$primary" in
  pg1) expected=172.28.20.11;;
  pg2) expected=172.28.20.12;;
  pg3) expected=172.28.20.13;;
  *) exit 2;;
esac
[[ "$old_address" == "$expected" ]] || { echo "FAIL: proxy points to $old_address, expected $expected"; exit 1; }
marker="demo_$(date +%s)_$$"
sql "CREATE TABLE IF NOT EXISTS ha_test(marker text PRIMARY KEY); INSERT INTO ha_test VALUES ('$marker');"
id=$(docker compose ps -q "$primary")
[[ -n "$id" ]] || { echo 'FAIL: no primary container ID'; exit 1; }
restore_needed=0
restore(){
  local rc=$?
  trap - EXIT INT TERM
  if (( restore_needed )); then
    echo "Restoring $primary (without restarting dependencies)..."
    if ! timeout -k 2s 20s docker start "$id"; then
      echo "WARNING: start $primary manually: docker compose start $primary" >&2
      (( rc != 0 )) || rc=1
    fi
  fi
  exit "$rc"
}
trap restore EXIT
trap 'echo "Interrupted; restoring original node"; exit 130' INT
trap 'echo "Terminated; restoring original node"; exit 143' TERM
echo "Current primary: $primary ($old_address); test deadline ${limit}s"
restore_needed=1
begin=$SECONDS
timeout -k 2s 12s docker kill --signal SIGKILL "$id"
deadline=$((begin+limit))
attempt=0
while (( SECONDS < deadline )); do
  attempt=$((attempt+1))
  if reply=$(sql "SELECT host(inet_server_addr()) || '|' || EXISTS(SELECT 1 FROM ha_test WHERE marker='$marker')::text WHERE NOT pg_is_in_recovery();" 2>/dev/null); then
    IFS='|' read -r address survived <<<"$reply"
    if [[ -n "$address" && "$address" != "$old_address" && "$survived" == "true" ]] && (( SECONDS < deadline )); then
      # Уникальный маркер для каждой попытки записи.
      after="${marker}_after_${attempt}"
      if written=$(sql "INSERT INTO ha_test VALUES ('$after') RETURNING marker;" 2>/dev/null) && [[ "$written" == "$after" ]]; then
        elapsed=$((SECONDS-begin))
        if (( elapsed > limit )); then
          echo "FAIL: new primary $address recovered and retained $marker, but exceeded deadline (${elapsed}s)"
          exit 1
        fi
        echo "PASS: new primary $address accepts writes and retained $marker; measured recovery ${elapsed}s"
        if (( elapsed > 60 )); then echo 'WARNING: exceeds documented 60s MTTR objective'; fi
        exit 0
      fi
    fi
  fi
  echo "Waiting for a new writable primary: $((SECONDS-begin))s / ${limit}s"
  (( SECONDS < deadline )) && sleep 2
done
echo "FAIL: no verified failover within ${limit}s (last probe may add several seconds)."
echo 'Check Patroni and data-proxy logs; the stopped node will be restored now.'
exit 1
