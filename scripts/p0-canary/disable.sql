\set ON_ERROR_STOP on
BEGIN;
SET LOCAL lock_timeout = '5s';
SELECT pg_advisory_xact_lock(1847219, 1);
UPDATE public.geogrid_budget SET manual_standard_enabled = false
WHERE current_database() = 'geogrid_queue'
  AND scope_type = 'system' AND scope_key = 'default';
COMMIT;
