#!/bin/sh
set -eu
export RABBITMQ_DEFAULT_USER=chess
export RABBITMQ_DEFAULT_PASS="$(cat /run/chess-secrets/rabbit_pw)"
export RABBITMQ_ERLANG_COOKIE="$(cat /run/chess-secrets/rabbit_cookie)"
mkdir -p /var/lib/rabbitmq
printf '%s' "$RABBITMQ_ERLANG_COOKIE" >/var/lib/rabbitmq/.erlang.cookie
chown rabbitmq:rabbitmq /var/lib/rabbitmq/.erlang.cookie
chmod 400 /var/lib/rabbitmq/.erlang.cookie
unset RABBITMQ_ERLANG_COOKIE
rabbitmq-plugins enable --offline rabbitmq_prometheus
exec docker-entrypoint.sh rabbitmq-server
