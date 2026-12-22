#!/bin/sh
set -eu
mkdir -p /var/lib/postgresql/data
chown postgres:postgres /var/lib/postgresql/data
chmod 700 /var/lib/postgresql/data
export PATRONI_POSTGRESQL_AUTHENTICATION_SUPERUSER_PASSWORD="$(cat /run/chess-secrets/pg_pw)"
export PATRONI_POSTGRESQL_AUTHENTICATION_REPLICATION_PASSWORD="$(cat /run/chess-secrets/repl_pw)"
export PATRONI_SUPERUSER_PASSWORD="$PATRONI_POSTGRESQL_AUTHENTICATION_SUPERUSER_PASSWORD"
export PATRONI_REPLICATION_PASSWORD="$PATRONI_POSTGRESQL_AUTHENTICATION_REPLICATION_PASSWORD"
cat >/tmp/patroni.yml <<YAML
scope: chess
namespace: /service/
name: ${PATRONI_NAME}
restapi:
  listen: 0.0.0.0:8008
  connect_address: ${PATRONI_PG_ADDRESS}:8008
etcd3:
  hosts: [etcd1:2379, etcd2:2379, etcd3:2379]
bootstrap:
  dcs:
    ttl: 20
    loop_wait: 5
    retry_timeout: 5
    maximum_lag_on_failover: 1048576
    synchronous_mode: true
    synchronous_mode_strict: true
    postgresql:
      use_pg_rewind: true
      use_slots: true
      parameters:
        wal_level: replica
        max_wal_senders: 10
        max_replication_slots: 10
        wal_log_hints: 'on'
        password_encryption: scram-sha-256
  initdb:
    - encoding: UTF8
    - data-checksums
  pg_hba:
    - local all all trust
    - host all all 127.0.0.1/32 scram-sha-256
    - host all all ::1/128 scram-sha-256
    - host replication replicator 127.0.0.1/32 scram-sha-256
    - host replication replicator 172.28.20.0/24 scram-sha-256
    - host all all 172.28.20.0/24 scram-sha-256
postgresql:
  listen: 0.0.0.0:5432
  connect_address: ${PATRONI_PG_ADDRESS}:5432
  data_dir: /var/lib/postgresql/data/pgdata
  bin_dir: /usr/lib/postgresql/16/bin
  authentication:
    superuser:
      username: postgres
      password: "$PATRONI_SUPERUSER_PASSWORD"
    replication:
      username: replicator
      password: "$PATRONI_REPLICATION_PASSWORD"
  parameters:
    unix_socket_directories: /tmp
  remove_data_directory_on_rewind_failure: true
  remove_data_directory_on_diverged_timelines: true
YAML
chmod 600 /tmp/patroni.yml
chown postgres:postgres /tmp/patroni.yml
exec gosu postgres patroni /tmp/patroni.yml
