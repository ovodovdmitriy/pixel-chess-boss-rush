#!/bin/sh
set -eu
export PGPASSWORD="$(cat /run/chess-secrets/pg_pw)"
export PGHOST=data-proxy PGUSER=postgres
file="${1:-$(ls -1t /backups/chess-*.dump | head -n 1)}"
test -f "$file"
pg_restore -l "$file" >/dev/null
# Only a dedicated test database, never production chess.
psql -v ON_ERROR_STOP=1 -d postgres -c 'DROP DATABASE IF EXISTS chess_restore WITH (FORCE)' -c 'CREATE DATABASE chess_restore OWNER chess'
pg_restore --exit-on-error --no-owner --role=chess -d chess_restore "$file"
psql -v ON_ERROR_STOP=1 -d chess_restore -c 'SELECT count(*) AS users FROM users' -c 'SELECT count(*) AS games FROM games' -c 'SELECT count(*) AS processed_events FROM processed_events'
echo "Restored $file into chess_restore (original database untouched)"
