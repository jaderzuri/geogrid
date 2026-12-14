\set ON_ERROR_STOP on
BEGIN;
SET LOCAL lock_timeout = '5s';
DO $$
BEGIN
    IF current_database() <> 'geogrid_queue'
       OR EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'p0_worker' AND rolcanlogin)
       OR EXISTS (SELECT 1 FROM pg_stat_activity WHERE usename = 'p0_worker')
       OR NOT EXISTS (
           SELECT 1 FROM public.geogrid_budget
           WHERE scope_type='system' AND scope_key='default' AND NOT manual_standard_enabled
       )
    THEN
        RAISE EXCEPTION 'Disable Standard, restore workflow bindings and drain the worker first';
    END IF;

    IF EXISTS (
        SELECT 1 FROM pg_shdepend d
        WHERE d.refclassid = 'pg_authid'::regclass AND d.deptype = 'o'
          AND d.refobjid IN (SELECT oid FROM pg_roles WHERE rolname IN ('p0_worker', 'p0_worker_executor'))
          AND NOT (
              d.refobjid = 'p0_worker_executor'::regrole
              AND d.dbid = (SELECT oid FROM pg_database WHERE datname = current_database())
              AND (
                  (d.classid = 'pg_namespace'::regclass
                   AND d.objid = 'p0_worker_api'::regnamespace)
                  OR (d.classid = 'pg_proc'::regclass AND EXISTS (
                      SELECT 1 FROM pg_proc p
                      WHERE p.oid = d.objid AND p.pronamespace = 'p0_worker_api'::regnamespace
                  ))
              )
          )
    ) THEN
        RAISE EXCEPTION 'Dedicated worker roles own objects outside their API schema';
    END IF;
END;
$$;
DROP OWNED BY p0_worker, p0_worker_executor RESTRICT;
DROP ROLE p0_worker, p0_worker_executor;
COMMIT;
