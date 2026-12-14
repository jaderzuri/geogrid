\set ON_ERROR_STOP on
BEGIN;
INSERT INTO public.geogrid_manual_standard_batches(batch_id,operator_id,fingerprint,commercial_approval)
VALUES (:'batch'::uuid,'fixture',:'batch',jsonb_build_object(
    'operator','fixture','batch_id',:'batch','total_usd','0.009000','requests',
    jsonb_build_object(:'request',jsonb_build_object(
        'business_id',:'business'::bigint,'keyword',:'keyword','grid_size',3,
        'spacing_km',1,'points',9,'priority',1,'unit_ceiling',0.001000
    ))
));
INSERT INTO public.geogrid_requests (
    request_id,idempotency_key,payload_fingerprint,campaign_id,contact_name,company_name,
    email,whatsapp,city,state,google_maps_url,keyword,consent_at,total_points,
    manual_business_id,manual_batch_id,grid_size,spacing_km,standard_priority,manual_unit_cost_ceiling_usd
) VALUES (
    :'request'::uuid,'manual-standard:'||:'request',:'batch','manual-standard','','Fixture',
    '','','','','',:'keyword',now(),9,:'business'::bigint,:'batch'::uuid,3,1,1,.001
);
COMMIT;
