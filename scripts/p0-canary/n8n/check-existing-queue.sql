-- Fixture only. Exercise the existing non-manual ingress and pre-submission recovery.
\set ON_ERROR_STOP on
BEGIN;
INSERT INTO public.geogrid_budget (scope_type,scope_key,cap_amount_usd)
VALUES ('event','fixture-landing',0.009000);
INSERT INTO public.geogrid_requests (
    request_id,idempotency_key,payload_fingerprint,campaign_id,contact_name,company_name,
    email,whatsapp,city,state,google_maps_url,keyword,consent_at,total_points,created_at
) VALUES (
    '00000000-0000-4000-8000-000000000002','fixture-landing','fixture','fixture-landing',
    'Fixture','Fixture','','','','','https://example.test/','fixture',now(),9,now()-interval '1 day'
);

SET LOCAL ROLE p0_worker;
SET LOCAL search_path = p0_worker_api, public;
SELECT request_id, claim_token
FROM geogrid_claim_processor_request('fixture-landing') \gset
SELECT geogrid_prepare_tasks(
    :'request_id'::uuid, :'claim_token'::uuid, 'landing-fixture', '1', 0, 0,
    (SELECT jsonb_agg(jsonb_build_object('row', r, 'col', c, 'lat', 0, 'lng', 0))
       FROM generate_series(0, 2) r CROSS JOIN generate_series(0, 2) c)
);
RESET ROLE;
UPDATE public.geogrid_requests SET claim_expires_at=now()-interval '1 second'
WHERE request_id=:'request_id'::uuid;
SET LOCAL ROLE p0_worker;
SELECT * FROM geogrid_recover_expired_work();
RESET ROLE;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM public.geogrid_requests
        WHERE request_id='00000000-0000-4000-8000-000000000002'
          AND status='queued' AND budget_reserved_usd=0 AND task_post_authorization_count=0
    ) OR EXISTS (
        SELECT 1 FROM public.geogrid_tasks
        WHERE request_id='00000000-0000-4000-8000-000000000002'
    ) OR NOT EXISTS (
        SELECT 1 FROM public.geogrid_crm_outbox
        WHERE request_id='00000000-0000-4000-8000-000000000002'
          AND event_type='diagnostic_status_changed'
    ) THEN
        RAISE EXCEPTION 'Regression in existing queue or safe recovery';
    END IF;
    RAISE NOTICE 'PASS: existing Landing claim, status outbox event and pre-submission lease recovery';
END;
$$;
ROLLBACK;
