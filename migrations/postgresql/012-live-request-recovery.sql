BEGIN;

-- Permanent tombstones serialize an abandoned browser request with any late POST.
CREATE TABLE IF NOT EXISTS geogrid_live_request_discards (
    idempotency_key UUID PRIMARY KEY,
    operator_id TEXT NOT NULL,
    discarded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE geogrid_live_scans
    ADD COLUMN IF NOT EXISTS depth SMALLINT NOT NULL DEFAULT 20 CHECK (depth BETWEEN 20 AND 100);

CREATE TABLE IF NOT EXISTS geogrid_live_depth_tariffs (
    depth SMALLINT PRIMARY KEY CHECK (depth BETWEEN 21 AND 100),
    unit_cost_usd NUMERIC(12,6) NOT NULL CHECK (unit_cost_usd > 0 AND unit_cost_usd < 1000000),
    evidence_reference TEXT NOT NULL CHECK (length(trim(evidence_reference)) BETWEEN 1 AND 512),
    approved_by TEXT NOT NULL CHECK (length(trim(approved_by)) BETWEEN 1 AND 100),
    approved_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    enabled BOOLEAN NOT NULL DEFAULT FALSE
);

COMMIT;
