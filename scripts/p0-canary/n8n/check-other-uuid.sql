-- Fixture only. All staging and reservations are rolled back.
\set ON_ERROR_STOP on
BEGIN;
ALTER TABLE public.geogrid_requests DISABLE TRIGGER geogrid_p0_manual_canary_guard;
UPDATE public.geogrid_requests
   SET request_id = '00000000-0000-4000-8000-000000000001'
 WHERE request_id = :'allowed_request'::uuid;

SELECT request_id, claim_token, budget_reserved_usd
FROM public.geogrid_claim_processor_request('fixture-other') \gset

SELECT public.geogrid_prepare_tasks(
    :'request_id'::uuid, :'claim_token'::uuid, 'other-fixture', '1', 0, 0,
    (SELECT jsonb_agg(jsonb_build_object('row', r, 'col', c, 'lat', 0, 'lng', 0))
       FROM generate_series(0, 2) r CROSS JOIN generate_series(0, 2) c)
);
ALTER TABLE public.geogrid_requests ENABLE TRIGGER geogrid_p0_manual_canary_guard;
SELECT set_config('fixture.other_claim', :'claim_token', true);
SET LOCAL ROLE p0_worker;
SET LOCAL search_path = p0_worker_api, public;

DO $$
BEGIN
    BEGIN
        PERFORM geogrid_authorize_task_post(
            '00000000-0000-4000-8000-000000000001'::uuid,
            current_setting('fixture.other_claim')::uuid, 'other-fixture'
        );
        RAISE EXCEPTION 'Unexpected authorization for other UUID';
    EXCEPTION WHEN insufficient_privilege THEN
        IF SQLERRM <> 'Manual Standard canary authorization denied' THEN
            RAISE;
        END IF;
        RAISE NOTICE 'PASS: existing claim, reservation and grid cannot authorize another UUID';
    END;
END;
$$;
ROLLBACK;
