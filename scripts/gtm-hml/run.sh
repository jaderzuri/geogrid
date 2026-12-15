#!/usr/bin/env bash
# Run only with local fixtures. The workflow harness remaps HTTP targets and uses an internal Docker network.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
for name in GEOGRID_FINANCE_DATABASE_URL GEOGRID_DB GEOGRID_TEST_LIVE_POSTGRES_DSN             GEOGRID_MANUAL_STANDARD_ENABLED GEOGRID_STANDARD_DEPTH_100_ENABLED; do
  if [[ -n ${!name:-} ]]; then
    printf 'Unset %s before running this isolated rehearsal.\n' "$name" >&2
    exit 2
  fi
done
if [[ ${DOCKER_HOST:-} || ${DOCKER_CONTEXT:-} ]] ||
   [[ $(docker context inspect --format '{{.Endpoints.docker.Host}}') != unix:///var/run/docker.sock ]]; then
  echo 'A local Docker socket is required.' >&2
  exit 2
fi
for image in postgres:16-alpine python:3.12-slim n8nio/n8n:1.123.21; do
  docker image inspect "$image" >/dev/null
done
: "${GEOGRID_TEST_MAPLIBRE_ASSETS:?Set the local pinned MapLibre and Leaflet asset directory}"
export GEOGRID_TEST_MAP_LAYOUT_ASSETS="$GEOGRID_TEST_MAPLIBRE_ASSETS"
export PYTHON="${PYTHON:-python}"
bash scripts/gtm-hml/upgrade-postgres.sh
bash scripts/gtm-hml/upgrade-sqlite.sh
"$PYTHON" -m pytest -q -rs tests
for suite in test_live_finance_postgresql test_manual_standard_postgresql test_p0_manual_canary_postgresql test_p511_crm_postgresql test_manual_commercial_postgresql; do
  bash scripts/p0-canary/test-local.sh "tests/$suite.py"
done
GEOGRID_TEST_STANDARD_DEPTH=100 bash scripts/p0-canary/test-local.sh tests/test_manual_commercial_postgresql.py
for scenario in normal extended; do
  GEOGRID_TEST_REAL_FASTAPI=1 bash scripts/p0-canary/n8n/run.sh "$scenario" \
    workflows/n8n/02-processador-standard.json workflows/n8n/03-recuperacao-resultados.json
done
for scenario in lost journal; do
  GEOGRID_TEST_REAL_FASTAPI=0 bash scripts/p0-canary/n8n/run.sh "$scenario" \
    workflows/n8n/02-processador-standard.json workflows/n8n/03-recuperacao-resultados.json
done
