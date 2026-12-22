#!/bin/sh
set -eu
export PGPASSWORD="$(cat /run/bootstrap/pg_pw)" MONITOR_PW="$(cat /run/monitor/password)"
psql -v ON_ERROR_STOP=1 -h data-proxy -U postgres -d postgres <<'SQL'
\getenv monitor_password MONITOR_PW
SELECT format('CREATE ROLE chess_metrics LOGIN PASSWORD %L', :'monitor_password')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='chess_metrics') \gexec
ALTER ROLE chess_metrics LOGIN PASSWORD :'monitor_password';
GRANT pg_monitor TO chess_metrics;
GRANT CONNECT ON DATABASE chess, postgres TO chess_metrics;
SQL
echo 'PostgreSQL monitoring role ready'
