# Sourced by run.sh, only in the isolated test scenario.
seed() {
  local lot
  lot=$(printf 'aaaaaaaa-0000-4000-8000-%012d' "$1")
  req=$(python3 -c 'from uuid import UUID,uuid5; import sys; print(uuid5(UUID(sys.argv[1]),"0"))' "$lot")
  psql -v "batch=$lot" -v "request=$req" -v "business=$2" -v "keyword=$3" < "$script_dir/commercial-seed.sql"
}
expect_state() { [[ $(state) == "$1" ]] || { state; exit 1; }; }
state_for() {
  psql -c "SELECT status,task_post_authorization_count FROM public.geogrid_requests WHERE request_id='$1'"
}
assert_mock() {
  docker exec "$mock" python -c '
import json,sys,urllib.request
s=json.load(urllib.request.urlopen("http://127.0.0.1:8081/state"))
print(s)
post,get,completed=map(int,sys.argv[1:])
assert s["counts"]==dict(task_post=post,task_get=get,places=0,crm_events=0)
assert s["completed_scans"]==completed and s["points"]==completed*9
' "$@"
}

seed 1 1 fixture-first
first=$req
seed 2 2 fixture-second
second=$req
req=$first
execute 2
expect_state 'submitted|1|consumed|9'
execute 2
[[ $(state_for "$second") == 'queued|0' ]]
execute 3
expect_state 'done|1|consumed|9'
req=$second
execute 2
expect_state 'submitted|1|consumed|9'
execute 3
expect_state 'done|1|consumed|9'

seed 3 2 fixture-journal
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
psql -c "UPDATE geogrid_paid_response_journal
           SET recovery_lease_expires_at=now()-interval '1 second',next_attempt_at=now()
           WHERE request_id='$req' AND recovery_token IS NOT NULL AND recovered_at IS NULL"
docker restart "$n8n" >/dev/null
execute 2
expect_state 'submitted|1|consumed|9'
execute 3
expect_state 'done|1|consumed|9'
assert_mock 3 27 3

seed 4 1 fixture-budget
execute 2
expect_state 'budget_blocked|0|none|0'
assert_mock 3 27 3

# Compare persisted state before and after a closed, settled rollback.
snapshot() {
  psql -c "
  SELECT md5(string_agg(row_to_json(r)::text,',' ORDER BY r.request_id)) FROM geogrid_requests r;
  SELECT md5(string_agg(row_to_json(j)::text,',' ORDER BY j.request_id)) FROM geogrid_paid_response_journal j;
  SELECT md5(string_agg(row_to_json(b)::text,',' ORDER BY b.scope_key)) FROM geogrid_budget b WHERE b.scope_type IN ('daily','event');"
}
psql < "$repo/scripts/p0-canary/disable.sql"
before=$(snapshot)
psql < "$repo/scripts/manual-commercial/rollback.sql"
[[ $(snapshot) == "$before" ]]
[[ $(psql -c "SELECT tgenabled FROM pg_trigger WHERE tgname='geogrid_p0_manual_canary_guard'") == O ]]
psql < "$repo/scripts/manual-commercial/install.sql"
# Independent simulated event headroom for the lost-receipt scenario. Capacity remains nine.
psql -c "UPDATE geogrid_budget SET cap_amount_usd=.026 WHERE scope_type='event' AND scope_key='manual-standard';
        UPDATE geogrid_budget SET manual_standard_enabled=true WHERE scope_type='system' AND scope_key='default';"
seed 5 1 fixture-lost
execute 2
expect_state 'submission_uncertain|1|held_uncertain|0'
docker restart "$n8n" >/dev/null
execute 2
execute 3
expect_state 'submission_uncertain|1|held_uncertain|0'
assert_mock 4 27 3
psql < "$repo/scripts/p0-canary/disable.sql"
if psql < "$repo/scripts/manual-commercial/rollback.sql" > blocked-rollback.log 2>&1; then
  echo 'Rollback should reject the uncertain receipt' >&2
  exit 1
fi
grep -q 'Close and reconcile' blocked-rollback.log
printf '%s\n' 'PASS commercial: capacity, sequential batch, budget, journal, lost receipt, rollback'
