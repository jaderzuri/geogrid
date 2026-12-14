\set ON_ERROR_STOP on
BEGIN;
SET LOCAL lock_timeout = '5s';
SELECT pg_advisory_xact_lock(1847219, 1);
LOCK TABLE public.geogrid_requests IN SHARE ROW EXCLUSIVE MODE;
DO $$
BEGIN
    IF current_database() <> 'geogrid_queue'
       OR NOT EXISTS (SELECT 1 FROM public.geogrid_budget
                      WHERE scope_type='system' AND scope_key='default' AND NOT manual_standard_enabled)
       OR EXISTS (SELECT 1 FROM public.geogrid_requests
                  WHERE campaign_id='manual-standard'
                    AND ((status NOT IN ('done','failed','cancelled','budget_blocked','manual_review')
                         AND NOT (status='partial' AND finished_at IS NOT NULL))
                         OR budget_reserved_usd <> 0
                         OR budget_reservation_state IN ('reserved','held_uncertain','held_unknown_cost')))
    THEN RAISE EXCEPTION 'Close and reconcile the Standard manual queue first'; END IF;

    IF EXISTS (SELECT 1 FROM pg_trigger WHERE tgrelid='public.geogrid_requests'::regclass
               AND tgname='geogrid_p0_manual_canary_guard') THEN
        ALTER TABLE public.geogrid_requests ENABLE TRIGGER geogrid_p0_manual_canary_guard;
    END IF;
END;
$$;
DROP TRIGGER geogrid_manual_commercial_guard ON public.geogrid_requests;
DROP TRIGGER geogrid_manual_approval_immutable ON public.geogrid_manual_standard_batches;
DROP FUNCTION public.geogrid_manual_commercial_guard();
-- Keep commercial_approval as evidence for previously settled requests.
COMMIT;
