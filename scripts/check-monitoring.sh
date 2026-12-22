#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
docker compose exec -T metrics-gateway python -u - "${MONITOR_CHECK_TIMEOUT:-45}" < monitoring/check_monitoring.py
