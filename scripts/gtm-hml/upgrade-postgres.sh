#!/usr/bin/env bash
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
source_pg=
restored_pg=
work=$(mktemp -d)
trap 'for cid in "$source_pg" "$restored_pg"; do if [[ -n "$cid" ]]; then docker rm -fv "$cid" >/dev/null; fi; done; rm -f "$work/reference.dump"; rmdir "$work"' EXIT
start_pg() {
  docker run --rm --detach --pull never --network none -e POSTGRES_PASSWORD=synthetic-only postgres:16-alpine
}
sql() {
  local cid=$1
  shift
  docker exec -i "$cid" psql -X -v ON_ERROR_STOP=1 -U postgres -d geogrid_queue "$@"
}
prepare() {
  local cid=$1
  for _ in {1..45}; do
    if docker exec "$cid" pg_isready -h 127.0.0.1 -q; then
      docker exec "$cid" createdb -U postgres geogrid_queue
      return
    fi
    sleep 1
  done
  return 1
}
source_pg=$(start_pg)
prepare "$source_pg"
for file in workflows/n8n/sql/00[1-8]* migrations/postgresql/0{09,10,11,12}-*.sql; do
  sql "$source_pg" -q < "$file"
done
sql "$source_pg" -q <<'SQL'
INSERT INTO geogrid_budget(scope_type,scope_key,cap_amount_usd,spent_amount_usd,reserved_amount_usd)
VALUES ('event','manual-standard',0.03,0.0054,0.009);
SQL
umask 077
docker exec "$source_pg" pg_dump -U postgres -Fc geogrid_queue > "$work/reference.dump"
restored_pg=$(start_pg)
prepare "$restored_pg"
docker exec -i "$restored_pg" pg_restore -U postgres --exit-on-error -d geogrid_queue < "$work/reference.dump"
baseline=$(sql "$source_pg" -Atc "SELECT row_to_json(b)::text FROM geogrid_budget b ORDER BY scope_type,scope_key")
compare_budget() {
  [[ $(sql "$restored_pg" -Atc "SELECT row_to_json(b)::text FROM geogrid_budget b ORDER BY scope_type,scope_key") == "$baseline" ]]
}
compare_budget
echo 'PASS PostgreSQL backup restored in separate instance; balances match'
git show 75adaeb9f24729463790c8b07d25bec27098f86e:scripts/p0-canary/install-worker.sql | sql "$restored_pg" -q
sql "$restored_pg" -q < migrations/postgresql/015-standard-prospecting-depth.sql
sql "$restored_pg" -q <<'SQL'
DO $$
BEGIN
    IF NOT has_function_privilege('p0_worker','p0_worker_api.geogrid_authorize_standard_depth(uuid,uuid,text)','EXECUTE')
       OR has_function_privilege('p0_worker','public.geogrid_authorize_standard_depth(uuid,uuid,text)','EXECUTE')
       OR has_table_privilege('p0_worker','public.geogrid_standard_depth_tariffs','UPDATE')
       OR EXISTS (SELECT 1 FROM pg_roles WHERE rolname IN ('p0_worker','p0_worker_executor') AND rolsuper)
       OR EXISTS (SELECT 1 FROM public.geogrid_standard_depth_tariffs WHERE enabled) THEN
        RAISE EXCEPTION 'Unexpected worker privilege or enabled tariff';
    END IF;
END $$;
SQL
compare_budget
echo 'PASS migration 015 and restricted worker; balances unchanged'
sql "$restored_pg" -q < scripts/p0-canary/remove-worker.sql
sql "$restored_pg" -q < migrations/postgresql/015-standard-prospecting-depth.sql
sql "$restored_pg" -q < scripts/p0-canary/install-worker.sql
compare_budget
echo 'PASS role rollback and reinstallation with additive schema and balances preserved'
