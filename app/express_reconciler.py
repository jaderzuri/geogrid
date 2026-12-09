"""Reconcile abandoned Express requests without recovering visitor tokens."""

import logging
import os
import sqlite3
import time

import psycopg

from . import commercial_store, db

_BATCH_SIZE = 100
_LOG = logging.getLogger(__name__)


def reconcile_batch(dsn: str, after: str = "") -> tuple[str, int, int]:
    """Release only explicitly proved terminal entries from this batch."""
    with db.connect() as connection:
        candidates = connection.execute(
            "SELECT d.request_id, l.status_token_hash "
            "FROM commercial_diagnostics d JOIN commercial_leads l ON l.id = d.lead_id "
            "WHERE d.confirmed_provider_id = 'google_places' AND d.queue_settled_at IS NULL "
            "AND d.request_id > ? ORDER BY d.request_id LIMIT ?",
            (after, _BATCH_SIZE),
        ).fetchall()
    if not candidates:
        return "", 0, 0

    requested = {row["request_id"]: row["status_token_hash"] for row in candidates}
    with psycopg.connect(
        dsn, connect_timeout=3,
        options="-c default_transaction_read_only=on -c lock_timeout=2000 -c statement_timeout=5000",
    ) as connection:
        rows = connection.execute(
            "SELECT request_id, status, cancelled "
            "FROM public.geogrid_express_settled_batch(%s::uuid[], %s::text[])",
            (list(requested), list(requested.values())),
        ).fetchall()

    # Finish the authoritative read before writing to SQLite. Missing rows,
    # timeouts, and connection failures provide no evidence of settlement.
    settled = 0
    for request_id, status, cancelled in rows:
        key = str(request_id)
        if key not in requested or status not in {"done", "partial", "failed"}:
            continue
        local_status = "failed" if status == "failed" else None
        notice = "cancelled" if status == "failed" and cancelled is True else None
        commercial_store.reconcile_express_queue(key, local_status, notice=notice, settled=True)
        settled += 1
    return candidates[-1]["request_id"], len(requested), settled


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    dsn = os.environ.get("GEOGRID_EXPRESS_RECONCILER_DATABASE_URL", "").strip()
    if not dsn or not os.environ.get("GEOGRID_DB", "").strip() or not db.DB_PATH.is_file():
        _LOG.error("Express reconciliation requires a dedicated database connection and the existing SQLite volume")
        return 2

    cursor = ""
    while True:
        try:
            cursor, checked, settled = reconcile_batch(dsn, cursor)
            if checked:
                _LOG.info("Express reconciliation checked=%d settled_proofs=%d", checked, settled)
        except (psycopg.Error, sqlite3.Error, KeyError, ValueError):
            # Connection diagnostics may include infrastructure details or secrets.
            _LOG.warning("Express reconciliation incomplete; unconfirmed requests remain held")
        time.sleep(30)


if __name__ == "__main__":
    raise SystemExit(main())
