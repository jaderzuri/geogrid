#!/usr/bin/env bash
set -e
cid=
for attempt in 1 2 3; do
  if cid=$(docker run --rm --pull never -d -p 127.0.0.1::5432 -e POSTGRES_PASSWORD=p0_local_fixture postgres:16-alpine); then
    break
  fi
  cid=
done
[[ -n "$cid" ]]
trap 'docker rm -fv "$cid" >/dev/null' EXIT
for i in $(seq 1 30); do if docker exec "$cid" pg_isready -h 127.0.0.1 -U postgres -q; then break; fi; sleep 1; done
docker exec "$cid" createdb -U postgres geogrid_queue
for f in workflows/n8n/sql/00[1-8]* migrations/postgresql/*.sql; do docker exec -i "$cid" psql -X -q -U postgres -d geogrid_queue -v ON_ERROR_STOP=1 < "$f"; done
# Exercise the dedicated role package and rollback on the same disposable schema.
for f in scripts/p0-canary/install-worker.sql scripts/p0-canary/remove-worker.sql; do
  docker exec -i "$cid" psql -X -q -U postgres -d geogrid_queue -v ON_ERROR_STOP=1 < "$f"
done
ep=$(docker port "$cid" 5432/tcp)
GEOGRID_TEST_LIVE_POSTGRES_DSN="postgresql://postgres:p0_local_fixture@$ep/geogrid_queue" "${PYTHON:-python}" -m pytest -xq --tb=short -p no:cacheprovider "${1:-tests/test_p0_manual_canary_postgresql.py}"
