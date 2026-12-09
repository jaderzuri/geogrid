BEGIN;

ALTER FUNCTION public.geogrid_express_financially_settled(UUID)
    SET search_path = pg_catalog, public, pg_temp;

-- Grant only this function to the isolated reconciler role. The result
-- requires both the request ID and its stored FastAPI capability digest.
CREATE OR REPLACE FUNCTION public.geogrid_express_settled_batch(
    p_request_ids UUID[], p_token_hashes TEXT[]
)
RETURNS TABLE (request_id UUID, status TEXT, cancelled BOOLEAN)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
    SELECT r.request_id, r.status,
        r.status = 'failed' AND COALESCE(r.error_category = 'express_cancelled', FALSE)
    FROM unnest(p_request_ids, p_token_hashes) AS candidate(request_id, token_hash)
    JOIN public.geogrid_requests r ON r.request_id = candidate.request_id
    JOIN public.geogrid_status_tokens st
      ON st.request_id = r.request_id AND st.token_sha256 = candidate.token_hash
    WHERE cardinality(p_request_ids) = cardinality(p_token_hashes)
      AND cardinality(p_request_ids) BETWEEN 1 AND 100
      AND public.geogrid_express_financially_settled(r.request_id);
$$;

REVOKE ALL ON FUNCTION public.geogrid_express_settled_batch(UUID[], TEXT[]) FROM PUBLIC;

COMMIT;
