\set ON_ERROR_STOP on
BEGIN;
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '20s';
SELECT pg_advisory_xact_lock(1847219, 1);
LOCK TABLE public.geogrid_requests IN SHARE ROW EXCLUSIVE MODE;

DO $$
BEGIN
    IF current_database() <> 'geogrid_queue'
       OR NOT EXISTS (
           SELECT 1 FROM public.geogrid_budget
           WHERE scope_type = 'system' AND scope_key = 'default'
             AND enabled AND NOT manual_standard_enabled
             AND max_pending_tasks = 9 AND estimated_task_cost_usd = 0.001000
             AND daily_cap_usd = 0.100000 AND default_event_cap_usd = 0.050000
       )
       OR EXISTS (
           SELECT 1 FROM public.geogrid_requests
           WHERE campaign_id = 'manual-standard'
             AND (status NOT IN ('done', 'failed', 'cancelled') OR budget_reserved_usd > 0)
       )
    THEN
        RAISE EXCEPTION 'Canary preconditions failed';
    END IF;
END;
$$;

CREATE FUNCTION public.geogrid_p0_manual_canary_guard()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog AS $$
DECLARE
    must_validate boolean;
BEGIN
    IF TG_OP = 'INSERT' THEN
        must_validate := NEW.campaign_id = 'manual-standard' OR NEW.manual_batch_id IS NOT NULL;
    ELSE
        must_validate := (
            OLD.campaign_id = 'manual-standard' OR NEW.campaign_id = 'manual-standard'
            OR OLD.manual_batch_id IS NOT NULL OR NEW.manual_batch_id IS NOT NULL
        ) AND (
            NEW.task_post_authorization_count IS DISTINCT FROM OLD.task_post_authorization_count
            OR (NEW.budget_reservation_state = 'reserved'
                AND OLD.budget_reservation_state IS DISTINCT FROM 'reserved')
        );
    END IF;

    IF must_validate AND (
        NEW.campaign_id IS DISTINCT FROM 'manual-standard'
        OR NEW.request_id IS DISTINCT FROM TG_ARGV[0]::uuid
        OR NEW.manual_batch_id IS DISTINCT FROM TG_ARGV[1]::uuid
        OR NEW.manual_business_id IS DISTINCT FROM TG_ARGV[2]::bigint
        OR NEW.keyword IS DISTINCT FROM TG_ARGV[3]
        OR NEW.standard_priority IS DISTINCT FROM 1
        OR NEW.total_points IS DISTINCT FROM 9
        OR NEW.grid_size IS DISTINCT FROM 3
        OR NEW.spacing_km IS DISTINCT FROM 1
        OR (TG_OP = 'INSERT' AND NEW.task_post_authorization_count IS DISTINCT FROM 0)
        OR (TG_OP = 'UPDATE' AND NEW.budget_reserved_usd IS DISTINCT FROM 0.009000)
    ) THEN
        RAISE EXCEPTION 'Manual Standard canary authorization denied' USING ERRCODE = '42501';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER geogrid_p0_manual_canary_guard
BEFORE INSERT OR UPDATE OF budget_reservation_state, task_post_authorization_count
ON public.geogrid_requests FOR EACH ROW
EXECUTE FUNCTION public.geogrid_p0_manual_canary_guard(
    :'request_id', :'batch_id', :'business_id', :'keyword'
);

INSERT INTO public.geogrid_budget(scope_type, scope_key, cap_amount_usd)
VALUES ('event', 'manual-standard', 0.009000);
UPDATE public.geogrid_budget SET manual_standard_enabled = true
WHERE scope_type = 'system' AND scope_key = 'default';
COMMIT;
