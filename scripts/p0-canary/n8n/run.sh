#!/usr/bin/env bash
set -euo pipefail
if [[ $# != 3 ]]; then
  echo "Usage: bash run.sh normal|extended|lost|journal|commercial workflow-02.json workflow-03.json" >&2
  exit 2
fi
case "$1" in normal|extended|lost|journal|commercial) ;; *) exit 2 ;; esac
source02=$(realpath "$2")
source03=$(realpath "$3")
script_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd "$script_dir/../../.." && pwd)
scratch=$(mktemp -d)
cd "$scratch"
name=p0n8n-$$
pg=$name-pg
n8n=$name-n8n
mock=$name-mock
cleanup() {
  docker rm -fv "$n8n" "$mock" "$pg" >/dev/null 2>&1 || true
  docker network rm "$name" >/dev/null 2>&1 || true
  if [[ "$1" == 0 ]]; then
    rm -rf -- "$scratch"
  else
    printf 'Local logs and sanitized fixtures: %s\n' "$scratch" >&2
  fi
}
trap 'cleanup "$?"' EXIT
python3 "$script_dir/prepare.py" "$source02" "$source03"
chmod 644 w2.json w3.json
docker network create --internal "$name" >/dev/null
docker run -d --pull=never --network "$name" --network-alias postgres --name "$pg" -e POSTGRES_PASSWORD=fixture -e POSTGRES_DB=geogrid_queue postgres:16-alpine >/dev/null
for i in {1..30}; do if docker exec "$pg" pg_isready -h 127.0.0.1 -q; then break; fi; sleep 1; done
psql() { docker exec -i "$pg" psql -X -U postgres -d geogrid_queue -v ON_ERROR_STOP=1 -Atq "$@"; }
for f in "$repo"/workflows/n8n/sql/00[1-8]* "$repo"/migrations/postgresql/*.sql; do psql < "$f"; done
psql -c "UPDATE geogrid_budget SET enabled=true,daily_cap_usd=.1,default_event_cap_usd=.05,estimated_task_cost_usd=.001,max_pending_tasks=9,new_diagnostics_per_minute=100 WHERE scope_type='system'; UPDATE geogrid_retry_policy SET response_recovery_enabled=true WHERE policy_key='processor';"
batch=aaaaaaaa-0000-4000-8000-000000000001
req=$(python3 -c "from uuid import UUID,uuid5; print(uuid5(UUID('$batch'),'0'))")
psql -v "batch_id=$batch" -v "request_id=$req" -v business_id=1 -v keyword=fixture < "$repo/scripts/p0-canary/install.sql"
if [[ "$1" == commercial ]]; then
  psql < "$repo/scripts/p0-canary/disable.sql"
  psql < "$repo/scripts/manual-commercial/install.sql"
  # Synthetic currency only. Keep the nine-task cap unchanged.
  psql -c "UPDATE geogrid_budget SET cap_amount_usd=.0198 WHERE scope_type='event' AND scope_key='manual-standard';
           UPDATE geogrid_budget SET manual_standard_enabled=true WHERE scope_type='system' AND scope_key='default';"
else
depth=20
if [[ "$1" == extended ]]; then
  depth=100
  psql -c 'INSERT INTO geogrid_standard_depth_tariffs VALUES (100,.001,true)'
fi
psql -c "INSERT INTO geogrid_manual_standard_batches(batch_id,operator_id,fingerprint) VALUES ('$batch','fixture','fixture');
INSERT INTO geogrid_requests (request_id,idempotency_key,payload_fingerprint,campaign_id,contact_name,company_name,email,whatsapp,city,state,google_maps_url,keyword,consent_at,total_points,manual_business_id,manual_batch_id,grid_size,spacing_km,standard_priority,manual_unit_cost_ceiling_usd,standard_depth) VALUES ('$req','fixture','fixture','manual-standard','','Fixture','','','','','','fixture',now(),9,1,'$batch',3,1,1,.001,$depth);"
fi
psql < "$repo/scripts/p0-canary/install-worker.sql"
psql -c "ALTER ROLE p0_worker LOGIN PASSWORD 'fixture-worker-only';"
docker exec -i -e PGPASSWORD=fixture-worker-only "$pg" psql -h 127.0.0.1 -X \
  -U p0_worker -d geogrid_queue -v ON_ERROR_STOP=1 \
  < "$repo/scripts/p0-canary/check-worker.sql"
if [[ "$1" != commercial && "$1" != extended ]]; then
  psql -v "allowed_request=$req" < "$script_dir/check-other-uuid.sql"
  psql < "$script_dir/check-existing-queue.sql"
fi

docker run -d --pull=never --network "$name" --network-alias mock --name "$mock" -e "REQUEST_ID=$req" -e "SCENARIO=${1:-normal}" -e MOCK_DATAFORSEO_USER=fixture -e MOCK_DATAFORSEO_PASSWORD=fixture -v "$script_dir/mock.py:/tmp/mock.py:ro" -v "$repo/tests/integration/mock_services.py:/tmp/mock_services.py:ro" python:3.12-slim python /tmp/mock.py >/dev/null
docker run -d --pull=never --network "$name" --name "$n8n" --entrypoint sh -e HTTP_PROXY= -e HTTPS_PROXY= -e ALL_PROXY= -e http_proxy= -e https_proxy= -e all_proxy= -e NO_PROXY=mock,postgres -e no_proxy=mock,postgres -e N8N_DIAGNOSTICS_ENABLED=false -e N8N_VERSION_NOTIFICATIONS_ENABLED=false -v "$PWD/w2.json:/tmp/w2.json:ro" -v "$PWD/w3.json:/tmp/w3.json:ro" n8nio/n8n:1.123.21 -c 'sleep 600' >/dev/null
docker exec -i "$n8n" sh -c 'cat >/tmp/creds.json' <<'JSON'
[{"id":"P0MockPostgres01","name":"P0 isolated PostgreSQL","type":"postgres","data":{"host":"postgres","database":"geogrid_queue","user":"p0_worker","password":"fixture-worker-only","port":5432,"ssl":"disable","sshTunnel":false}}]
JSON
docker exec "$n8n" n8n import:credentials --input=/tmp/creds.json > import.log 2>&1
for i in 2 3; do docker exec "$n8n" n8n import:workflow --input="/tmp/w$i.json" >> import.log 2>&1; done
execute() { docker exec "$n8n" n8n execute --id="P0MockWorkflow0$1" > "execute-$1.log" 2>&1; }
state() { psql -c "SELECT status,task_post_authorization_count,budget_reservation_state,(SELECT count(*) FROM geogrid_tasks WHERE request_id='$req' AND task_id IS NOT NULL) FROM geogrid_requests WHERE request_id='$req'"; }
case "${1:-normal}" in
commercial)
  source "$script_dir/commercial.sh"
  ;;
lost)
  execute 2
  [[ $(state) == 'submission_uncertain|1|held_uncertain|0' ]] || { state; exit 1; }
  docker restart "$n8n" >/dev/null
  execute 2
  execute 3
  [[ $(psql -c "SELECT task_post_authorization_count=1 AND budget_reserved_usd=.009 AND task_post_response_saved_at IS NULL FROM geogrid_requests WHERE request_id='$req'") == t ]]
  docker exec "$mock" python -c 'import json,urllib.request; s=json.load(urllib.request.urlopen("http://127.0.0.1:8081/state")); print(s); assert s["counts"]==dict(task_post=1,task_get=0,places=0,crm_events=0)'
  ;;
journal)
  psql <<'SQL'
CREATE FUNCTION fail_fixture() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'synthetic persistence failure'; END; $$;
CREATE TRIGGER fail_fixture BEFORE UPDATE OF task_id ON geogrid_tasks
FOR EACH ROW WHEN (OLD.task_id IS NULL AND NEW.task_id IS NOT NULL)
EXECUTE FUNCTION fail_fixture();
SQL
  if execute 2; then
    echo 'Expected synthetic persistence failure' >&2
    exit 1
  fi
  grep -q 'synthetic persistence failure' execute-2.log
  [[ $(psql -c "SELECT count(*) FROM geogrid_paid_response_journal WHERE request_id='$req' AND recovered_at IS NULL") == 1 ]]
  psql -c 'DROP TRIGGER fail_fixture ON geogrid_tasks;'
  psql -c "SELECT recovery_attempts, recovery_token IS NOT NULL, next_attempt_at <= now() FROM geogrid_paid_response_journal WHERE request_id='$req'"
  # Advance only the fixture's expired-worker lease instead of sleeping five minutes.
  psql -c "UPDATE geogrid_paid_response_journal
            SET recovery_lease_expires_at=now()-interval '1 second', next_attempt_at=now()
            WHERE request_id='$req' AND recovery_token IS NOT NULL AND recovered_at IS NULL"
  docker restart "$n8n" >/dev/null
  execute 2
  [[ $(state) == 'submitted|1|consumed|9' ]] || { state; exit 1; }
  [[ $(psql -c "SELECT count(*) FROM geogrid_paid_response_journal WHERE request_id='$req' AND recovered_at IS NOT NULL") == 1 ]]
  execute 3
  [[ $(state) == 'done|1|consumed|9' ]] || { state; exit 1; }
  docker exec "$mock" python -c 'import json,urllib.request; s=json.load(urllib.request.urlopen("http://127.0.0.1:8081/state")); print(s); assert s["points"]==9 and s["complete"] and s["counts"]==dict(task_post=1,task_get=9,places=0,crm_events=0)'
  ;;
normal|extended)
  execute 2
  [[ $(state) == 'submitted|1|consumed|9' ]] || { state; exit 1; }
  execute 2
  docker restart "$n8n" >/dev/null
  execute 3
  [[ $(state) == 'done|1|consumed|9' ]] || { state; exit 1; }
  execute 3
  docker exec "$mock" python -c 'import json,urllib.request; s=json.load(urllib.request.urlopen("http://127.0.0.1:8081/state")); print(s); assert s["points"]==9 and s["complete"] and s["counts"]==dict(task_post=1,task_get=9,places=0,crm_events=0)'
  if [[ "$1" == extended ]]; then
    docker exec "$mock" python -c 'import json,urllib.request; s=json.load(urllib.request.urlopen("http://127.0.0.1:8081/state")); assert s["extended"] == 9'
  fi
  ;;
esac
