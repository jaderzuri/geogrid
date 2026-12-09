\set ON_ERROR_STOP on
BEGIN READ ONLY;
SET LOCAL statement_timeout = '10s';
SET LOCAL lock_timeout = '2s';

SELECT current_setting('server_version_num')::integer BETWEEN 160000 AND 169999 AS pg16,
       current_setting('transaction_read_only') = 'on' AS read_only,
       NOT r.rolsuper AS non_superuser
FROM pg_catalog.pg_roles r WHERE r.rolname = current_user \gset

WITH required(table_name, column_name) AS (
    VALUES ('geogrid_requests', 'request_id'),
           ('geogrid_requests', 'budget_reserved_usd'),
           ('geogrid_requests', 'budget_reservation_state'),
           ('geogrid_requests', 'task_post_authorization_count'),
           ('geogrid_requests', 'actual_cost_known'),
           ('geogrid_requests', 'next_attempt_at'),
           ('geogrid_status_tokens', 'token_sha256'),
           ('geogrid_tasks', 'poll_token'),
           ('geogrid_paid_response_journal', 'recovered_at'),
           ('geogrid_budget', 'reserved_amount_usd'),
           ('geogrid_crm_outbox', 'claim_token'),
           ('geogrid_live_scan_queries', 'authorized_at'),
           ('geogrid_live_scans', 'depth')
)
SELECT NOT EXISTS (
    SELECT 1 FROM required r
    WHERE NOT EXISTS (
        SELECT 1 FROM pg_catalog.pg_attribute a
        WHERE a.attrelid = to_regclass(format('public.%I', r.table_name))
          AND a.attname = r.column_name AND a.attnum > 0 AND NOT a.attisdropped
    )
) AND to_regprocedure('public.geogrid_claim_next_request(text)') IS NOT NULL
  AND to_regprocedure('public.geogrid_get_public_status(uuid,text)') IS NOT NULL
  AND to_regclass('public.geogrid_manual_standard_batches') IS NOT NULL AS compatible \gset

SELECT to_regprocedure('public.geogrid_express_financially_settled(uuid)') IS NOT NULL AS has_013,
       to_regprocedure('public.geogrid_express_settled_batch(uuid[],text[])') IS NOT NULL AS has_014;

\echo pg16=:pg16 read_only=:read_only non_superuser=:non_superuser compatible=:compatible
\if :compatible
\else
DO $$ BEGIN RAISE EXCEPTION 'P6.2 incompatible PostgreSQL catalog'; END $$;
\endif
\if :pg16
\else
DO $$ BEGIN RAISE EXCEPTION 'P6.2 requires validation on PostgreSQL 16'; END $$;
\endif
\if :non_superuser
\else
DO $$ BEGIN RAISE EXCEPTION 'Use the dedicated read-only staging identity'; END $$;
\endif
ROLLBACK;
