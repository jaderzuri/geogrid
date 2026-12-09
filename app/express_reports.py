"""Persistent Express Basic PDF jobs and private report storage."""

import asyncio
import hashlib
import secrets
import logging
import os
import sqlite3
import time
import uuid

from . import db, server_reports
from .commercial import _enabled

_LOG = logging.getLogger(__name__)
_LEASE_SECONDS = 120
_MAX_PDF_BYTES = 10 * 1024 * 1024
_ELIGIBLE = """
    d.product_id = 'express' AND d.grid_size = 3
    AND (s.result_provider = 'simulator' OR
         (s.result_provider = 'dataforseo_standard' AND d.confirmed_provider_id = 'google_places'
          AND d.queue_settled_at IS NOT NULL))
    AND s.status = 'done' AND s.finished IS NOT NULL AND s.total = 9
"""


def enabled() -> bool:
    return _enabled(os.environ.get("GEOGRID_EXPRESS_BASIC_PDF_ENABLED"))


def report_state(diagnostic_id: str) -> str:
    with db.connect() as connection:
        row = connection.execute(
            "SELECT status FROM express_basic_reports WHERE diagnostic_id = ?", (diagnostic_id,)
        ).fetchone()
    return row["status"] if row else "pending" if enabled() else "disabled"


def issue_access(diagnostic_id: str, lead_id: str) -> tuple[str, int] | None:
    ttl = int(os.environ.get("GEOGRID_EXPRESS_PDF_ACCESS_TTL_SECONDS", "3600"))
    if not 60 <= ttl <= 86400:
        raise ValueError("invalid Basic PDF access lifetime")
    token = secrets.token_hex(32)
    expires_at = int(time.time()) + ttl
    with db.connect() as connection:
        issued = connection.execute(
            f"""INSERT INTO express_basic_pdf_access (diagnostic_id, lead_id, token_hash, expires_at)
                SELECT d.id, d.lead_id, ?, ?
                FROM commercial_diagnostics d JOIN scans s ON s.id = d.scan_id
                JOIN express_basic_reports r ON r.diagnostic_id = d.id
                WHERE d.id = ? AND d.lead_id = ? AND r.status = 'ready' AND {_ELIGIBLE}
                ON CONFLICT(diagnostic_id) DO UPDATE SET
                    token_hash = excluded.token_hash, expires_at = excluded.expires_at, revoked_at = NULL""",
            (_token_hash(token), expires_at, diagnostic_id, lead_id),
        )
        return (token, expires_at) if issued.rowcount else None


def revoke_access(diagnostic_id: str, lead_id: str) -> None:
    with db.connect() as connection:
        connection.execute(
            """UPDATE express_basic_pdf_access SET revoked_at = ?
               WHERE diagnostic_id = ? AND lead_id = ? AND revoked_at IS NULL""",
            (int(time.time()), diagnostic_id, lead_id),
        )


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def read_pdf(diagnostic_id: str, token: str) -> bytes | None:
    with db.connect() as connection:
        row = connection.execute(
            f"""SELECT r.pdf
                FROM commercial_diagnostics d JOIN scans s ON s.id = d.scan_id
                JOIN express_basic_reports r ON r.diagnostic_id = d.id
                JOIN express_basic_pdf_access a ON a.diagnostic_id = d.id AND a.lead_id = d.lead_id
                WHERE d.id = ? AND a.token_hash = ? AND a.revoked_at IS NULL
                    AND a.expires_at > ? AND r.status = 'ready' AND {_ELIGIBLE}""",
            (diagnostic_id, _token_hash(token), int(time.time())),
        ).fetchone()
    return row["pdf"] if row else None


def claim_report() -> tuple[str, int, str, int] | None:
    now = int(time.time())
    with db.connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            "UPDATE express_basic_reports SET status = 'failed', claim_token = NULL, updated_at = ? "
            "WHERE status = 'rendering' AND attempts = 3 AND retry_after <= ?",
            (db.now(), now),
        )
        row = connection.execute(
            f"""SELECT d.id, s.id AS scan_id, COALESCE(r.attempts, 0) AS attempts
                FROM commercial_diagnostics d JOIN scans s ON s.id = d.scan_id
                LEFT JOIN express_basic_reports r ON r.diagnostic_id = d.id
                WHERE {_ELIGIBLE} AND (r.status IS NULL OR (
                    r.status IN ('retry', 'rendering') AND r.retry_after <= ? AND r.attempts < 3))
                ORDER BY COALESCE(r.retry_after, 0), d.created_at, d.id LIMIT 1""",
            (now,),
        ).fetchone()
        if not row:
            return None
        token = uuid.uuid4().hex
        attempts = row["attempts"] + 1
        connection.execute(
            """INSERT INTO express_basic_reports
                (diagnostic_id, status, attempts, claim_token, retry_after, updated_at)
                VALUES (?, 'rendering', ?, ?, ?, ?)
                ON CONFLICT (diagnostic_id) DO UPDATE SET status = 'rendering',
                    attempts = excluded.attempts, claim_token = excluded.claim_token,
                    retry_after = excluded.retry_after, updated_at = excluded.updated_at""",
            (row["id"], attempts, token, now + _LEASE_SECONDS, db.now()),
        )
        return row["id"], row["scan_id"], token, attempts


def finish_report(diagnostic_id: str, token: str, attempts: int, pdf: bytes | None) -> bool:
    status = "ready" if pdf else "failed" if attempts >= 3 else "retry"
    retry_after = int(time.time()) + 60 * attempts if status == "retry" else 0
    with db.connect() as connection:
        result = connection.execute(
            """UPDATE express_basic_reports
               SET status = ?, claim_token = NULL, retry_after = ?, pdf = ?, updated_at = ?
               WHERE diagnostic_id = ? AND status = 'rendering' AND claim_token = ?""",
            (status, retry_after, pdf, db.now(), diagnostic_id, token),
        )
        return result.rowcount == 1


async def process_one() -> bool:
    job = await asyncio.to_thread(claim_report)
    if job is None:
        return False
    diagnostic_id, scan_id, token, attempts = job
    pdf = None
    try:
        scan = await asyncio.to_thread(db.get_scan, scan_id)
        if scan and scan["status"] == "done":
            async with asyncio.timeout(40):
                response = await server_reports.basic_pdf([scan])
            if response.body.startswith(b"%PDF-") and len(response.body) <= _MAX_PDF_BYTES:
                pdf = response.body
    except Exception:  # A failed render must not stop the durable worker.
        _LOG.warning("Express Basic PDF rendering deferred")
    await asyncio.to_thread(finish_report, diagnostic_id, token, attempts, pdf)
    return True


async def run() -> None:
    while True:
        try:
            if await process_one():
                continue
        except (sqlite3.Error, OSError):
            _LOG.warning("Express Basic PDF worker will retry after a storage error")
        await asyncio.sleep(5)
