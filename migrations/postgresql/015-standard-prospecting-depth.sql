BEGIN;
ALTER TABLE public.geogrid_requests
    ADD COLUMN IF NOT EXISTS standard_depth smallint NOT NULL DEFAULT 20 CHECK (standard_depth IN (20,100)),
    ADD COLUMN IF NOT EXISTS standard_depth_v2_authorized boolean NOT NULL DEFAULT false;
CREATE TABLE IF NOT EXISTS public.geogrid_standard_depth_tariffs (
    depth smallint PRIMARY KEY CHECK (depth = 100),
    unit_cost_usd numeric(12,6) NOT NULL CHECK (unit_cost_usd > 0 AND unit_cost_usd < 'Infinity'),
    enabled boolean NOT NULL DEFAULT false
);
REVOKE ALL ON public.geogrid_standard_depth_tariffs FROM PUBLIC;

CREATE OR REPLACE FUNCTION public.geogrid_guard_standard_depth()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND NEW.standard_depth <> OLD.standard_depth THEN
        RAISE EXCEPTION 'Standard depth is immutable';
    END IF;
    IF NEW.standard_depth = 100 AND (
        NEW.manual_batch_id IS NULL OR NEW.standard_priority IS DISTINCT FROM 1
        OR NEW.total_points IS DISTINCT FROM 9 OR NEW.manual_unit_cost_ceiling_usd IS NULL
    ) THEN
        RAISE EXCEPTION 'Standard depth requires an approved manual Normal 3x3 request';
    END IF;
    IF TG_OP = 'UPDATE' AND NEW.standard_depth = 100
       AND NEW.task_post_authorization_count > OLD.task_post_authorization_count THEN
        IF NOT NEW.standard_depth_v2_authorized OR NOT EXISTS (
            SELECT 1 FROM public.geogrid_standard_depth_tariffs t
            JOIN public.geogrid_budget b ON b.scope_type='system' AND b.scope_key='default'
            WHERE t.depth=100 AND t.enabled AND t.unit_cost_usd=NEW.manual_unit_cost_ceiling_usd
              AND t.unit_cost_usd=b.estimated_task_cost_usd
              AND NEW.budget_reserved_usd=9*t.unit_cost_usd
        ) THEN
            RAISE EXCEPTION 'Standard depth tariff or worker contract no longer authorized';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS geogrid_guard_standard_depth ON public.geogrid_requests;
CREATE TRIGGER geogrid_guard_standard_depth BEFORE INSERT OR UPDATE ON public.geogrid_requests
FOR EACH ROW EXECUTE FUNCTION public.geogrid_guard_standard_depth();

CREATE OR REPLACE FUNCTION public.geogrid_authorize_standard_depth(
    p_request_id uuid, p_claim_token uuid, p_scan_id text
) RETURNS smallint LANGUAGE plpgsql SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE depth smallint;
BEGIN
    PERFORM pg_advisory_xact_lock(1847219,1);
    UPDATE public.geogrid_requests r SET standard_depth_v2_authorized=true
    WHERE r.request_id=p_request_id AND r.claim_token=p_claim_token AND r.scan_id=p_scan_id
    RETURNING r.standard_depth INTO STRICT depth;
    PERFORM public.geogrid_authorize_task_post(p_request_id,p_claim_token,p_scan_id);
    RETURN depth;
END;
$$;

CREATE OR REPLACE FUNCTION public.geogrid_poll_standard_depth(p_task_id text, p_poll_token uuid)
RETURNS smallint LANGUAGE sql VOLATILE SET search_path = pg_catalog, public, pg_temp AS $$
    SELECT r.standard_depth FROM public.geogrid_requests r
    JOIN public.geogrid_tasks t ON t.request_id=r.request_id
    WHERE t.task_id=p_task_id AND t.poll_token=p_poll_token AND t.poll_expires_at > now()
      AND (r.standard_depth=20 OR r.standard_depth_v2_authorized)
$$;

REVOKE EXECUTE ON FUNCTION public.geogrid_authorize_standard_depth(uuid,uuid,text),
    public.geogrid_poll_standard_depth(text,uuid) FROM PUBLIC;
DO $$
BEGIN
    IF to_regrole('p0_worker_executor') IS NOT NULL THEN
        GRANT SELECT ON public.geogrid_standard_depth_tariffs TO p0_worker_executor;
        GRANT EXECUTE ON FUNCTION public.geogrid_authorize_standard_depth(uuid,uuid,text),
            public.geogrid_poll_standard_depth(text,uuid) TO p0_worker_executor;
        CREATE OR REPLACE FUNCTION p0_worker_api.geogrid_authorize_standard_depth(uuid,uuid,text)
        RETURNS smallint LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp
        AS 'SELECT public.geogrid_authorize_standard_depth($1,$2,$3)';
        CREATE OR REPLACE FUNCTION p0_worker_api.geogrid_poll_standard_depth(text,uuid)
        RETURNS smallint LANGUAGE sql SECURITY DEFINER SET search_path=pg_catalog,public,pg_temp
        AS 'SELECT public.geogrid_poll_standard_depth($1,$2)';
        ALTER FUNCTION p0_worker_api.geogrid_authorize_standard_depth(uuid,uuid,text) OWNER TO p0_worker_executor;
        ALTER FUNCTION p0_worker_api.geogrid_poll_standard_depth(text,uuid) OWNER TO p0_worker_executor;
        REVOKE ALL ON FUNCTION p0_worker_api.geogrid_authorize_standard_depth(uuid,uuid,text),
            p0_worker_api.geogrid_poll_standard_depth(text,uuid) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION p0_worker_api.geogrid_authorize_standard_depth(uuid,uuid,text),
            p0_worker_api.geogrid_poll_standard_depth(text,uuid) TO p0_worker;
    END IF;
END;
$$;
COMMIT;
