#!/bin/sh
set -eu
export PGPASSWORD="$(cat /run/chess-secrets/app_pw)"
export PGHOST=data-proxy PGUSER=chess PGDATABASE=chess
backup() {
  name="/backups/chess-$(date -u +%Y%m%dT%H%M%SZ).dump"
  pg_dump -Fc -f "$name.tmp" || return 1
  pg_restore -l "$name.tmp" >/dev/null || return 1
  mv "$name.tmp" "$name" || return 1
  find /backups -name 'chess-*.dump' -mtime +7 -delete
  echo "Backup: $name"
}
if [ "${1:-}" = once ]; then backup; exit; fi
while :; do if backup; then sleep 86400; else echo "Backup failed, retry in 60 sec"; sleep 60; fi; done
