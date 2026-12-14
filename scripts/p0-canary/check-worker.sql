\set ON_ERROR_STOP on
DO $$
DECLARE
    operation text;
BEGIN
    IF current_user <> 'p0_worker'
       OR to_regprocedure('geogrid_authorize_task_post(uuid,uuid,text)') IS DISTINCT FROM
          'p0_worker_api.geogrid_authorize_task_post(uuid,uuid,text)'::regprocedure
    THEN
        RAISE EXCEPTION 'Worker login or authorization search path mismatch';
    END IF;
    FOREACH operation IN ARRAY ARRAY[
        'UPDATE public.geogrid_budget SET cap_amount_usd=100',
        'UPDATE public.geogrid_requests SET task_post_authorization_count=1',
        'UPDATE public.geogrid_tasks SET state=''submitted''',
        'ALTER TABLE public.geogrid_requests DISABLE TRIGGER geogrid_p0_manual_canary_guard',
        'SET session_replication_role=replica',
        'SET ROLE p0_worker_executor',
        'CREATE TABLE public.p0_shadow(id integer)'
    ] LOOP
        BEGIN
            EXECUTE operation;
            RAISE EXCEPTION 'Worker unexpectedly allowed: %', operation;
        EXCEPTION WHEN insufficient_privilege THEN
            NULL;
        END;
    END LOOP;
END;
$$;
