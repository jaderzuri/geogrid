BEGIN;

-- Status may be terminal before a paid response or task is reconciled.
-- Accept only states that no worker can claim again through the normal queue.
CREATE OR REPLACE FUNCTION geogrid_express_financially_settled(p_request_id UUID)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
AS $$
    SELECT EXISTS (
        SELECT 1 FROM geogrid_requests r
        WHERE r.request_id = p_request_id
          AND r.status IN ('done', 'partial', 'failed')
          AND r.finished_at IS NOT NULL
          AND r.claim_token IS NULL
          AND r.next_attempt_at IS NULL
          AND r.budget_reserved_usd = 0
          AND r.budget_reservation_state IN ('none', 'released', 'consumed')
          AND (r.task_post_authorization_count = 0 OR
               (r.budget_reservation_state = 'consumed' AND r.actual_cost_known))
          AND NOT EXISTS (
              SELECT 1 FROM geogrid_tasks t
              WHERE t.request_id = r.request_id
                AND (t.state NOT IN ('done', 'no_results', 'failed') OR t.poll_token IS NOT NULL)
          )
          AND NOT EXISTS (
              SELECT 1 FROM geogrid_paid_response_journal j
              WHERE j.request_id = r.request_id AND j.recovered_at IS NULL
          )
    );
$$;

-- Reserved or paid rows require operator reconciliation. A missing row may
-- still arrive via a delayed enqueue, so it cannot be declared cancelled.
CREATE OR REPLACE FUNCTION geogrid_cancel_unclaimed_express(
    p_request_id UUID, p_status_token_hash TEXT
)
RETURNS TEXT
LANGUAGE plpgsql
AS $$
DECLARE
    r geogrid_requests%ROWTYPE;
BEGIN
    SELECT q.* INTO r
    FROM geogrid_requests q
    JOIN geogrid_status_tokens st ON st.request_id = q.request_id
    WHERE q.request_id = p_request_id AND st.token_sha256 = p_status_token_hash
    FOR UPDATE OF q, st;
    -- Recheck after the locks so a capability that expired while waiting
    -- cannot authorize cancellation or its idempotent replay.
    IF NOT FOUND OR NOT EXISTS (
        SELECT 1 FROM geogrid_status_tokens st
        WHERE st.request_id = p_request_id AND st.token_sha256 = p_status_token_hash
          AND st.revoked_at IS NULL AND st.expires_at > clock_timestamp()
    ) THEN
        RETURN 'not_confirmed';
    END IF;
    IF r.status = 'failed' AND r.error_category = 'express_cancelled'
        AND geogrid_express_financially_settled(p_request_id) THEN
        RETURN 'cancelled';
    END IF;
    IF r.status NOT IN ('queued', 'budget_blocked') OR r.claim_token IS NOT NULL
        OR r.task_post_authorization_count <> 0 OR r.budget_reserved_usd <> 0
        OR r.budget_reservation_state NOT IN ('none', 'released')
        OR EXISTS (SELECT 1 FROM geogrid_tasks WHERE request_id = p_request_id)
        OR EXISTS (SELECT 1 FROM geogrid_paid_response_journal WHERE request_id = p_request_id) THEN
        RETURN 'reconciliation_required';
    END IF;
    UPDATE geogrid_requests SET status = 'failed', error_category = 'express_cancelled',
        finished_at = now(), next_attempt_at = NULL, updated_at = now()
    WHERE request_id = p_request_id;
    RETURN 'cancelled';
END;
$$;

REVOKE EXECUTE ON FUNCTION geogrid_cancel_unclaimed_express(UUID, TEXT) FROM PUBLIC;

COMMIT;
