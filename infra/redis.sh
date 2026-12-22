#!/bin/sh
set -eu
exec redis-server --save "" --appendonly no --requirepass "$(cat /run/chess-secrets/redis_pw)" --maxmemory 64mb --maxmemory-policy allkeys-lru
