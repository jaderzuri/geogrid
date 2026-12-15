\set ON_ERROR_STOP on
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '20s';

DO $$
BEGIN
    IF current_database() <> 'geogrid_queue' THEN
        RAISE EXCEPTION 'Wrong database';
    END IF;
    -- SECURITY DEFINER calls unqualified objects inside the legacy public functions.
    IF EXISTS (
        SELECT 1
        FROM pg_namespace n
        CROSS JOIN LATERAL aclexplode(coalesce(n.nspacl, acldefault('n', n.nspowner))) a
        WHERE n.nspname = 'public' AND a.privilege_type = 'CREATE'
          AND a.grantee <> (SELECT oid FROM pg_roles WHERE rolname = 'pg_database_owner')
          AND NOT EXISTS (SELECT 1 FROM pg_roles r WHERE r.oid = a.grantee AND r.rolsuper)
    ) OR NOT EXISTS (
        SELECT 1 FROM pg_namespace n JOIN pg_roles r ON r.oid = n.nspowner
        WHERE n.nspname = 'public' AND (r.rolsuper OR r.rolname = 'pg_database_owner')
    ) OR NOT EXISTS (
        SELECT 1 FROM pg_database d JOIN pg_roles r ON r.oid = d.datdba
        WHERE d.datname = current_database() AND r.rolsuper
    ) THEN
        RAISE EXCEPTION 'public schema or database ownership is outside the trusted baseline';
    END IF;
END;
$$;

CREATE ROLE p0_worker NOLOGIN NOSUPERUSER NOCREATEROLE NOCREATEDB NOREPLICATION NOBYPASSRLS NOINHERIT;
CREATE ROLE p0_worker_executor NOLOGIN NOSUPERUSER NOCREATEROLE NOCREATEDB NOREPLICATION NOBYPASSRLS NOINHERIT;
ALTER ROLE p0_worker IN DATABASE geogrid_queue SET search_path = p0_worker_api, public;
GRANT CONNECT ON DATABASE geogrid_queue TO p0_worker;
CREATE SCHEMA p0_worker_api AUTHORIZATION p0_worker_executor;
REVOKE ALL ON SCHEMA p0_worker_api FROM PUBLIC;
GRANT USAGE ON SCHEMA p0_worker_api TO p0_worker;
GRANT USAGE ON SCHEMA public TO p0_worker, p0_worker_executor;
GRANT SELECT (request_id, scan_id, finished_at, status) ON public.geogrid_requests TO p0_worker;
GRANT SELECT, UPDATE ON public.geogrid_requests TO p0_worker_executor;
GRANT SELECT, INSERT, UPDATE ON public.geogrid_tasks, public.geogrid_budget,
    public.geogrid_execution_logs, public.geogrid_paid_response_journal TO p0_worker_executor;
-- Existing safe retry removes prepared points; existing non-manual status triggers journal an event.
GRANT DELETE ON public.geogrid_tasks TO p0_worker_executor;
GRANT INSERT (request_id, event_key, event_type, payload), SELECT (event_key)
    ON public.geogrid_crm_outbox TO p0_worker_executor;
GRANT SELECT ON public.geogrid_retry_policy, public.geogrid_standard_depth_tariffs TO p0_worker_executor;
GRANT EXECUTE ON FUNCTION public.geogrid_authorize_standard_depth(uuid,uuid,text),
    public.geogrid_poll_standard_depth(text,uuid) TO p0_worker_executor;
GRANT USAGE ON SEQUENCE public.geogrid_execution_logs_log_id_seq TO p0_worker_executor;
DO $$
DECLARE
 proc record;
 installed integer := 0;
BEGIN
 FOR proc IN
  SELECT p.*, pg_get_function_arguments(p.oid) AS args, pg_get_function_result(p.oid) AS result
  FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
  WHERE n.nspname='public' AND p.oid = ANY (ARRAY[
      'public.geogrid_authorize_standard_depth(uuid,uuid,text)'::regprocedure,
      'public.geogrid_poll_standard_depth(text,uuid)'::regprocedure,
      'public.geogrid_authorize_task_post(uuid,uuid,text)'::regprocedure,
      'public.geogrid_claim_paid_response_recovery(text)'::regprocedure,
      'public.geogrid_claim_pending_tasks(text,integer)'::regprocedure,
      'public.geogrid_claim_processor_request(text)'::regprocedure,
      'public.geogrid_finalize_request(uuid)'::regprocedure,
      'public.geogrid_journal_paid_response(uuid,uuid,text,jsonb)'::regprocedure,
      'public.geogrid_list_unreported_failures(integer)'::regprocedure,
      'public.geogrid_log_post_outcomes(uuid,uuid,text)'::regprocedure,
      'public.geogrid_mark_failed_points_reported(uuid,jsonb)'::regprocedure,
      'public.geogrid_mark_paid_response_recovered(uuid,uuid)'::regprocedure,
      'public.geogrid_mark_smartgrid_reported(uuid,smallint,smallint)'::regprocedure,
      'public.geogrid_prepare_tasks(uuid,uuid,text,text,double precision,double precision,jsonb)'::regprocedure,
      'public.geogrid_ready_to_finalize(uuid)'::regprocedure,
      'public.geogrid_record_processor_error(uuid,uuid,text,text,text,text,integer)'::regprocedure,
      'public.geogrid_record_task_result(uuid,smallint,smallint,text,uuid,text,integer,text,text,text,jsonb)'::regprocedure,
      'public.geogrid_recover_expired_work()'::regprocedure,
      'public.geogrid_save_post_response(uuid,uuid,jsonb,numeric)'::regprocedure
  ])
 LOOP
  IF proc.prosecdef OR proc.prokind <> 'f' THEN
   RAISE EXCEPTION 'Unexpected underlying routine: %', proc.oid::regprocedure;
  END IF;
  installed := installed + 1;
  EXECUTE format(
   'CREATE FUNCTION p0_worker_api.%I(%s) RETURNS %s LANGUAGE SQL SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS %L',
   proc.proname,proc.args,proc.result,
   format('SELECT * FROM public.%I(%s)',proc.proname,
     coalesce((SELECT string_agg('$'||i,',') FROM generate_series(1,proc.pronargs) i),''))
  );
  EXECUTE format('ALTER FUNCTION p0_worker_api.%I(%s) OWNER TO p0_worker_executor',proc.proname,oidvectortypes(proc.proargtypes));
 END LOOP;
 IF installed <> 19 THEN
    RAISE EXCEPTION 'Expected 19 exact entry points, found %', installed;
 END IF;
END $$;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA p0_worker_api FROM PUBLIC;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA p0_worker_api TO p0_worker;
COMMIT;
