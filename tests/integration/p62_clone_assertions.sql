-- Run only against the disposable clone after 012, 013 and 014.
\set ON_ERROR_STOP on
BEGIN;
DO $$
BEGIN
    ASSERT current_database() = 'geogrid_p62_clone', 'expected disposable clone';
END;
$$;
CREATE ROLE p62_clone_reader;
DO $$
BEGIN
    ASSERT NOT has_function_privilege('p62_clone_reader',
        'public.geogrid_express_settled_batch(uuid[],text[])', 'EXECUTE');
    ASSERT NOT has_function_privilege('p62_clone_reader',
        'public.geogrid_cancel_unclaimed_express(uuid,text)', 'EXECUTE');
    ASSERT NOT has_table_privilege('p62_clone_reader', 'public.geogrid_requests', 'SELECT,UPDATE');
END;
$$;
GRANT EXECUTE ON FUNCTION public.geogrid_express_settled_batch(uuid[],text[]) TO p62_clone_reader;

INSERT INTO geogrid_requests
    (request_id, idempotency_key, payload_fingerprint, campaign_id, contact_name,
     company_name, email, whatsapp, city, state, keyword, consent_at, status)
VALUES
    ('00000000-0000-4000-8000-000000000201', 'fixture-201', 'synthetic', 'fixture',
     'Fixture', 'Fixture', 'fixture@example.test', '+551100000000', 'São Paulo', 'SP', 'fixture', now(), 'queued'),
    ('00000000-0000-4000-8000-000000000202', 'fixture-202', 'synthetic', 'fixture',
     'Fixture', 'Fixture', 'fixture@example.test', '+551100000000', 'São Paulo', 'SP', 'fixture', now(), 'queued');

INSERT INTO geogrid_status_tokens (request_id, token_sha256, expires_at, revoked_at)
VALUES
    ('00000000-0000-4000-8000-000000000201', repeat('a', 64), now() - interval '1 minute', NULL),
    ('00000000-0000-4000-8000-000000000201', repeat('b', 64), now() + interval '1 minute', now()),
    ('00000000-0000-4000-8000-000000000201', repeat('c', 64), now() + interval '1 minute', NULL),
    ('00000000-0000-4000-8000-000000000202', repeat('d', 64), now() + interval '1 minute', NULL);

DO $$
DECLARE
    cancelled UUID := '00000000-0000-4000-8000-000000000201';
    held UUID := '00000000-0000-4000-8000-000000000202';
BEGIN
    ASSERT geogrid_cancel_unclaimed_express(cancelled, repeat('a',64)) = 'not_confirmed';
    ASSERT geogrid_cancel_unclaimed_express(cancelled, repeat('b',64)) = 'not_confirmed';
    ASSERT (SELECT status = 'queued' FROM geogrid_requests WHERE request_id = cancelled);
    ASSERT geogrid_cancel_unclaimed_express(cancelled, repeat('c',64)) = 'cancelled';
    ASSERT geogrid_cancel_unclaimed_express(cancelled, repeat('c',64)) = 'cancelled';
    PERFORM geogrid_revoke_status_token(cancelled, repeat('c',64));
    ASSERT geogrid_cancel_unclaimed_express(cancelled, repeat('c',64)) = 'not_confirmed';
    UPDATE geogrid_requests SET status = 'failed', finished_at = now(),
        budget_reserved_usd = 0.01, budget_reservation_state = 'reserved' WHERE request_id = held;
    ASSERT NOT geogrid_express_financially_settled(held);
    ASSERT geogrid_cancel_unclaimed_express(held, repeat('d',64)) = 'reconciliation_required';
    UPDATE geogrid_requests SET budget_reserved_usd = 0, budget_reservation_state = 'released'
        WHERE request_id = held;
    INSERT INTO geogrid_tasks(request_id,point_index,row_index,col_index,latitude,longitude,tag,state)
    VALUES (held, 0, 0, 0, -23.5, -46.6, 'fixture-reference', 'pending');
    ASSERT NOT geogrid_express_financially_settled(held);
    UPDATE geogrid_tasks SET state = 'failed' WHERE request_id = held;
    ASSERT geogrid_express_financially_settled(held);
END;
$$;

SET LOCAL ROLE p62_clone_reader;
DO $$
BEGIN
    ASSERT (SELECT cancelled FROM public.geogrid_express_settled_batch(
        ARRAY['00000000-0000-4000-8000-000000000201'::uuid], ARRAY[repeat('c',64)]));
    ASSERT NOT EXISTS (SELECT 1 FROM public.geogrid_express_settled_batch(
        ARRAY['00000000-0000-4000-8000-000000000201'::uuid], ARRAY[repeat('d',64)]));
    ASSERT NOT has_table_privilege(current_user, 'public.geogrid_requests', 'SELECT,UPDATE');
    ASSERT NOT has_function_privilege(current_user, 'public.geogrid_cancel_unclaimed_express(uuid,text)', 'EXECUTE');
END;
$$;
ROLLBACK;
SELECT 'OK: capability expiry, revocation, idempotence, held funds, pending work, proof scope, rollback' AS result;
