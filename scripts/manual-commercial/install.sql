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
    IF EXISTS (SELECT 1 FROM pg_trigger
               WHERE tgrelid='public.geogrid_requests'::regclass
                 AND tgname='geogrid_p0_manual_canary_guard' AND tgenabled <> 'O')
    THEN RAISE EXCEPTION 'Unexpected provisional guard state'; END IF;
END;
$$;

ALTER TABLE public.geogrid_manual_standard_batches
    ADD COLUMN IF NOT EXISTS commercial_approval jsonb;

CREATE FUNCTION public.geogrid_manual_commercial_guard()
RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    approval jsonb;
    operator_name text;
    row_contract jsonb;
BEGIN
    IF TG_TABLE_NAME = 'geogrid_manual_standard_batches' THEN
        IF ROW(NEW.batch_id,NEW.operator_id,NEW.fingerprint,NEW.commercial_approval)
           IS DISTINCT FROM ROW(OLD.batch_id,OLD.operator_id,OLD.fingerprint,OLD.commercial_approval)
        THEN RAISE EXCEPTION 'Commercial approval is immutable' USING ERRCODE='42501'; END IF;
        RETURN NEW;
    END IF;

    IF TG_OP = 'UPDATE' THEN
        IF OLD.manual_batch_id IS NULL AND OLD.campaign_id <> 'manual-standard'
           AND NEW.manual_batch_id IS NULL AND NEW.campaign_id <> 'manual-standard'
        THEN RETURN NEW; END IF;
        IF ROW(NEW.request_id,NEW.manual_batch_id,NEW.campaign_id,NEW.idempotency_key,
               NEW.payload_fingerprint,NEW.manual_business_id,NEW.keyword,NEW.grid_size,
               NEW.spacing_km,NEW.total_points,NEW.standard_priority,NEW.manual_unit_cost_ceiling_usd)
           IS DISTINCT FROM
           ROW(OLD.request_id,OLD.manual_batch_id,OLD.campaign_id,OLD.idempotency_key,
               OLD.payload_fingerprint,OLD.manual_business_id,OLD.keyword,OLD.grid_size,
               OLD.spacing_km,OLD.total_points,OLD.standard_priority,OLD.manual_unit_cost_ceiling_usd)
        THEN RAISE EXCEPTION 'Commercial request is immutable' USING ERRCODE='42501'; END IF;
        IF NEW.task_post_authorization_count < OLD.task_post_authorization_count
        THEN RAISE EXCEPTION 'Commercial authorization cannot be reset' USING ERRCODE='42501'; END IF;
        IF NEW.task_post_authorization_count = OLD.task_post_authorization_count
           AND NOT (NEW.budget_reservation_state='reserved'
                    AND OLD.budget_reservation_state IS DISTINCT FROM 'reserved')
        THEN RETURN NEW; END IF;
    ELSIF NEW.manual_batch_id IS NULL AND NEW.campaign_id <> 'manual-standard' THEN
        RETURN NEW;
    END IF;

    SELECT b.commercial_approval, b.operator_id INTO approval, operator_name
    FROM public.geogrid_manual_standard_batches b
    WHERE b.batch_id=NEW.manual_batch_id AND b.fingerprint=NEW.payload_fingerprint;
    row_contract := approval->'requests'->NEW.request_id::text;

    IF NEW.campaign_id IS DISTINCT FROM 'manual-standard'
       OR NEW.idempotency_key IS DISTINCT FROM ('manual-standard:' || NEW.request_id::text)
       OR operator_name IS NULL OR operator_name = ''
       OR approval->>'operator' IS DISTINCT FROM operator_name
       OR approval->>'batch_id' IS DISTINCT FROM NEW.manual_batch_id::text
       OR row_contract IS DISTINCT FROM jsonb_build_object(
           'business_id', NEW.manual_business_id, 'keyword', NEW.keyword,
           'grid_size', NEW.grid_size, 'spacing_km', NEW.spacing_km,
           'points', NEW.total_points, 'priority', NEW.standard_priority,
           'unit_ceiling', NEW.manual_unit_cost_ceiling_usd
       )
       OR (TG_OP='INSERT' AND (NEW.status <> 'queued' OR NEW.task_post_authorization_count <> 0
                              OR NEW.budget_reserved_usd <> 0))
       OR (TG_OP='UPDATE' AND (NEW.budget_reserved_usd <= 0 OR
                              NEW.budget_reserved_usd > NEW.total_points * NEW.manual_unit_cost_ceiling_usd))
    THEN RAISE EXCEPTION 'Commercial request not approved' USING ERRCODE='42501'; END IF;
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION public.geogrid_manual_commercial_guard() FROM PUBLIC;

CREATE TRIGGER geogrid_manual_approval_immutable
BEFORE UPDATE ON public.geogrid_manual_standard_batches
FOR EACH ROW EXECUTE FUNCTION public.geogrid_manual_commercial_guard();
CREATE TRIGGER geogrid_manual_commercial_guard
BEFORE INSERT OR UPDATE ON public.geogrid_requests
FOR EACH ROW EXECUTE FUNCTION public.geogrid_manual_commercial_guard();

DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_trigger WHERE tgrelid='public.geogrid_requests'::regclass
               AND tgname='geogrid_p0_manual_canary_guard') THEN
        ALTER TABLE public.geogrid_requests DISABLE TRIGGER geogrid_p0_manual_canary_guard;
    END IF;
END;
$$;
COMMIT;
