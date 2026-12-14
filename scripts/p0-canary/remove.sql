\set ON_ERROR_STOP on
BEGIN;
SET LOCAL lock_timeout = '5s';
SELECT pg_advisory_xact_lock(1847219, 1);
LOCK TABLE public.geogrid_requests IN SHARE ROW EXCLUSIVE MODE;
DO $$
BEGIN
    IF current_database() <> 'geogrid_queue'
       OR NOT EXISTS (
           SELECT 1 FROM public.geogrid_budget
           WHERE scope_type = 'system' AND scope_key = 'default' AND NOT manual_standard_enabled
       )
       OR EXISTS (
           SELECT 1 FROM public.geogrid_requests
           WHERE campaign_id = 'manual-standard'
             AND (status NOT IN ('done', 'failed', 'cancelled') OR budget_reserved_usd > 0)
       )
    THEN
        RAISE EXCEPTION 'Disable Standard manually and reconcile pending work before removal';
    END IF;
END;
$$;
DROP TRIGGER geogrid_p0_manual_canary_guard ON public.geogrid_requests;
DROP FUNCTION public.geogrid_p0_manual_canary_guard();
COMMIT;
