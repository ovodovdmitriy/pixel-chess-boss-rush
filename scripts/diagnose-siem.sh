#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
echo 'Docker logger configuration (no raw log payload):'
for name in waf modsecurity; do
 id=$(docker compose ps -q "$name")
 [ -n "$id" ] || { echo "$name is not running"; continue; }
 docker inspect --format '{{.Name}} {{.LogPath}} {{.HostConfig.LogConfig.Type}} {{index .HostConfig.LogConfig.Config "labels"}}' "$id"
 basename=$(docker inspect --format '{{.Id}}' "$id")
 if docker compose exec -T filebeat sh -c 'test -r "/var/lib/docker/containers/$1/$1-json.log"' sh "$basename"; then
   echo "$name: Filebeat can read Docker log file"
   if docker compose exec -T filebeat sh -c 'grep -q -E '"'"'"com\.docker\.compose\.project"[[:space:]]*:[[:space:]]*"chesssite"'"'"' "/var/lib/docker/containers/$1/$1-json.log"' sh "$basename"; then
     echo "$name: project labels present in JSON lines"
   else echo "$name: no matching project labels in current JSON log"; fi
 else echo "$name: JSON file not visible to Filebeat"; fi
done
docker compose exec -T metrics-gateway python -u - < monitoring/diagnose_siem.py
