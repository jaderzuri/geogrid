"""Operator intake for the existing Standard processor queue."""

import csv
import hashlib
import json
import os
from datetime import date
from decimal import Decimal
from io import StringIO
from typing import Literal
from uuid import UUID, uuid5

import psycopg
from psycopg.types.json import Jsonb
from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel, Field, StrictBool, ValidationError

from . import db, prospecting
from .commercial import landing_diagnostics_gate, prospecting_storage_approved
from .commercial_api import _require_admin_session, _require_secure_admin_request
from .grid import make_grid
from .landing import _check_origin
from .live_finance import LiveFinanceError, _connect, _lock_shared_ledger

router = APIRouter(prefix="/api/commercial/admin/standard-scans")
_EVENT = "manual-standard"
_MAX_OPEN_BATCHES = 3


def _permanent_mode() -> bool:
    return os.environ.get("GEOGRID_MANUAL_COMMERCIAL_ENABLED") == "true"


class CompanyScans(BaseModel):
    business_id: int = Field(gt=0)
    keywords: list[str] = Field(min_length=1, max_length=10)
    grid_size: Literal[3, 5, 7, 9] = 7
    spacing_km: float = Field(default=1, gt=0, le=50)


class StandardBatch(BaseModel):
    modality: Literal["normal", "priority"] = "normal"
    companies: list[CompanyScans] = Field(default_factory=list, max_length=10)
    csv_text: str | None = Field(default=None, max_length=24000)
    prospecting_depth: Literal[20, 100] = 20
    approved_total_usd: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=6)


def _operator(request: Request) -> str:
    _check_origin(request)
    _require_secure_admin_request(request)
    operator = _require_admin_session(request)
    if request.headers.get("x-geogrid-main") == "1" and not _permanent_mode():
        raise HTTPException(503, "Pesquisa Comercial 3×3 indisponível no momento.")
    if (_permanent_mode() and request.method == "POST"
            and request.headers.get("x-geogrid-manual") != "1"):
        raise HTTPException(403, "Confirmação de origem da operação ausente.")
    return operator


def _check_main_scope(request: Request, body: StandardBatch) -> None:
    if request.headers.get("x-geogrid-main") != "1":
        return
    if (body.modality != "normal" or body.csv_text is not None
            or len(body.companies) != 1 or body.companies[0].grid_size != 3):
        raise HTTPException(422, "Selecione Standard Normal e grade 3×3 para uma empresa.")


def _rows(body: StandardBatch) -> list[tuple]:
    companies = body.companies
    if body.csv_text is not None:
        if companies:
            raise HTTPException(422, "Informe empresas ou CSV.")
        try:
            reader = csv.DictReader(StringIO(body.csv_text.lstrip("\ufeff")), strict=True)
            if reader.fieldnames != ["business_id", "keywords", "grid_size", "spacing_km"]:
                raise ValueError("header")
            companies = [
                CompanyScans(
                    business_id=row["business_id"], keywords=row["keywords"].split("|"),
                    grid_size=int(row["grid_size"]), spacing_km=row["spacing_km"],
                )
                for row in reader
            ]
        except (ValueError, AttributeError, ValidationError, csv.Error) as error:
            raise HTTPException(422, "CSV inválido.") from error
    if not 1 <= len(companies) <= 10:
        raise HTTPException(422, "Informe de uma a dez empresas.")
    rows = []
    seen = set()
    for company in companies:
        business = db.get_business(company.business_id)
        if not business:
            raise HTTPException(404, "Empresa cadastrada não encontrada.")
        try:
            grid = make_grid(business["lat"], business["lng"], company.grid_size, company.spacing_km)
        except (TypeError, ValueError, OverflowError) as error:
            raise HTTPException(422, "Coordenadas inválidas.") from error
        if any(not (-90 <= p.lat <= 90 and -180 <= p.lng <= 180) for p in grid):
            raise HTTPException(422, "A grade excede os limites geográficos.")
        for raw in company.keywords:
            keyword = raw.strip()
            identity = (company.business_id, keyword.casefold())
            if not 2 <= len(keyword) <= 200 or identity in seen:
                raise HTTPException(422, "Palavra-chave inválida ou duplicada na empresa.")
            seen.add(identity)
            rows.append((company.business_id, keyword, company.grid_size, company.spacing_km, business["name"]))
    return rows


def _quote(connection, modality: str, rows: list[tuple], depth: int = 20) -> dict:
    control = connection.execute("""
        SELECT enabled, manual_standard_enabled, estimated_task_cost_usd,
               estimated_priority_task_cost_usd, max_pending_tasks
        FROM geogrid_budget WHERE scope_type = 'system' AND scope_key = 'default'
    """).fetchone()
    cost_field = "estimated_priority_task_cost_usd" if modality == "priority" else "estimated_task_cost_usd"
    price = control[cost_field] if control else None
    if price is not None and (not price.is_finite() or price <= 0):
        price = None
    total_points = sum(row[2] ** 2 for row in rows)
    enabled = bool(
        price and control["enabled"] and control["manual_standard_enabled"]
        and (control["max_pending_tasks"] or 0) >= max(row[2] ** 2 for row in rows)
        and os.environ.get("GEOGRID_MANUAL_STANDARD_ENABLED") == "true"
        and landing_diagnostics_gate()["enabled"]
    )
    if _permanent_mode():
        active = connection.execute("""
            SELECT EXISTS (SELECT 1 FROM pg_trigger
                           WHERE tgrelid='public.geogrid_requests'::regclass
                             AND tgname='geogrid_manual_commercial_guard' AND tgenabled IN ('O','A'))
                   AND NOT EXISTS (SELECT 1 FROM pg_trigger
                                   WHERE tgrelid='public.geogrid_requests'::regclass
                                     AND tgname='geogrid_p0_manual_canary_guard' AND tgenabled <> 'D') AS active
        """).fetchone()["active"]
        enabled = enabled and active
    if depth == 100:
        tariff = None
        if (enabled and _permanent_mode() and modality == "normal"
                and os.environ.get("GEOGRID_STANDARD_DEPTH_100_ENABLED") == "true"
                and prospecting_storage_approved() and all(row[2] == 3 for row in rows)):
            tariff = connection.execute("""
                SELECT unit_cost_usd FROM geogrid_standard_depth_tariffs
                WHERE depth=100 AND enabled
            """).fetchone()
        enabled = bool(tariff and tariff["unit_cost_usd"] == price)
        if not enabled:
            price = None
    return {
        "max_pending_tasks": control["max_pending_tasks"] if control else None,
        "required_capacity": max(row[2] ** 2 for row in rows),
        "enabled": enabled,
        "modality": modality,
        "prospecting_depth": depth,
        **({"blocked_reason": "Standard 100 exige grade 3×3 Normal, retenção e tarifa aprovadas."}
           if depth == 100 and not enabled else {}),
        "queries": total_points,
        "researches": len(rows),
        "unit_cost_usd": price,
        "total_usd": total_points * price if price else None,
    }


def _intake_budget(connection, operator: str) -> dict | None:
    return connection.execute("""
        WITH sys AS (
            SELECT daily_cap_usd, default_event_cap_usd FROM geogrid_budget
            WHERE scope_type='system' AND scope_key='default'
        ), pending AS (
            SELECT coalesce(sum(total_points * manual_unit_cost_ceiling_usd), 0) AS queued_cost
            FROM geogrid_requests WHERE campaign_id='manual-standard' AND status='queued'
              AND budget_reserved_usd=0
        )
        SELECT CASE WHEN sys.daily_cap_usd IS NOT NULL THEN
                       CASE WHEN day.scope_key IS NULL THEN sys.daily_cap_usd
                            WHEN day.cap_amount_usd IS NOT NULL THEN
                            least(day.cap_amount_usd,sys.daily_cap_usd)
                            - day.spent_amount_usd - day.reserved_amount_usd END END
                   - pending.queued_cost AS daily_free,
               CASE WHEN sys.default_event_cap_usd IS NOT NULL AND event.cap_amount_usd IS NOT NULL THEN
                    least(event.cap_amount_usd,sys.default_event_cap_usd)
                    - event.spent_amount_usd - event.reserved_amount_usd END
                   - pending.queued_cost AS event_free,
               CASE WHEN day.scope_key IS NULL THEN sys.daily_cap_usd
                    ELSE least(day.cap_amount_usd,sys.daily_cap_usd) END AS daily_cap,
               CASE WHEN event.scope_key IS NOT NULL
                    THEN least(event.cap_amount_usd,sys.default_event_cap_usd) END AS event_cap,
               (SELECT count(*) FROM geogrid_manual_standard_batches b
                WHERE b.operator_id=%s AND EXISTS (
                    SELECT 1 FROM geogrid_requests r WHERE r.manual_batch_id=b.batch_id
                      AND (r.status IN ('queued','claimed','scan_created','submitting',
                                        'submission_uncertain','submitted','processing')
                           OR (r.status='partial' AND r.finished_at IS NULL)
                           OR r.budget_reserved_usd>0))) AS open_batches
        FROM sys CROSS JOIN pending
        LEFT JOIN geogrid_budget day ON day.scope_type='daily'
             AND day.scope_key=to_char(now() AT TIME ZONE 'UTC','YYYY-MM-DD')
        LEFT JOIN geogrid_budget event ON event.scope_type='event' AND event.scope_key='manual-standard'
    """, (operator,)).fetchone()

def _check_intake_budget(control: dict | None, total: Decimal) -> None:
    if not control or any(control[key] is None or total > control[key]
                          for key in ("daily_free", "event_free")):
        raise HTTPException(409, "Orçamento diário ou do evento insuficiente para a fila.")
    if control["open_batches"] >= _MAX_OPEN_BATCHES:
        raise HTTPException(429, "Limite de lotes em andamento para o operador.")


class ManualBusiness(BaseModel):
    name: str = Field(min_length=2, max_length=200, pattern=r"\S")
    lat: float = Field(gt=-90, lt=90)
    lng: float = Field(ge=-180, le=180)


@router.post("/businesses", status_code=201)
def register_manual_business(body: ManualBusiness, request: Request):
    _operator(request)
    if request.headers.get("x-geogrid-manual") != "1":
        raise HTTPException(403, "Confirmação de origem da operação ausente.")
    name = body.name.strip()
    if len(name) < 2:
        raise HTTPException(422, "Informe o nome da empresa.")
    business_id = db.upsert_business({**body.model_dump(), "name": name})
    return {"id": business_id, "name": name}


@router.get("")
def batch_history(request: Request):
    operator = _operator(request)
    try:
        with _connect() as connection:
            rows = connection.execute("""
                SELECT batch_id, created_at
                FROM geogrid_manual_standard_batches
                WHERE operator_id = %s ORDER BY created_at DESC, batch_id DESC LIMIT 25
            """, (operator,)).fetchall()
            return {"batches": rows}
    except (LiveFinanceError, psycopg.Error) as error:
        raise HTTPException(503, "Fila financeira indisponível.") from error


@router.post("/quote")
def quote_batch(body: StandardBatch, request: Request):
    operator = _operator(request)
    _check_main_scope(request, body)
    rows = _rows(body)
    try:
        with _connect() as connection:
            quote = _quote(connection, body.modality, rows, body.prospecting_depth)
            if _permanent_mode() and quote["enabled"]:
                try:
                    budget = _intake_budget(connection, operator)
                    if budget:
                        quote["available_budget"] = {
                            key: str(budget[key]) if budget[key] is not None else None
                            for key in ("daily_free", "event_free", "daily_cap", "event_cap")
                        }
                    _check_intake_budget(budget, quote["total_usd"])
                except HTTPException as error:
                    quote.update(enabled=False, blocked_reason=error.detail)
            price = quote["unit_cost_usd"]
            quote["research_plan"] = [
                {
                    "business_id": business_id,
                    "business_name": name,
                    "keyword": keyword,
                    "grid_size": size,
                    "spacing_km": spacing,
                    "queries": size ** 2,
                    "estimated_usd": str(size ** 2 * price) if price else None,
                }
                for business_id, keyword, size, spacing, name in rows
            ]
            return {key: str(value) if isinstance(value, Decimal) else value
                    for key, value in quote.items()}
    except (LiveFinanceError, psycopg.Error) as error:
        raise HTTPException(503, "Fila financeira indisponível.") from error


@router.post("", status_code=202)
def enqueue_batch(body: StandardBatch, request: Request, idempotency_key: UUID = Header()):
    operator = _operator(request)
    _check_main_scope(request, body)
    rows = _rows(body)
    fingerprint = hashlib.sha256(json.dumps(
        [body.modality, [row[:4] for row in rows], *([100] if body.prospecting_depth == 100 else [])],
        ensure_ascii=False,
    ).encode()).hexdigest()
    try:
        with _connect() as connection:
            _lock_shared_ledger(connection)
            existing = connection.execute("""
                SELECT operator_id, fingerprint FROM geogrid_manual_standard_batches WHERE batch_id = %s
            """, (idempotency_key,)).fetchone()
            if existing:
                if existing["operator_id"] != operator or existing["fingerprint"] != fingerprint:
                    raise HTTPException(409, "Chave de idempotência já utilizada.")
                return {"batch_id": idempotency_key}
            quote = _quote(connection, body.modality, rows, body.prospecting_depth)
            if not quote["enabled"]:
                raise HTTPException(503, "Standard manual indisponível.")
            if body.approved_total_usd != quote["total_usd"]:
                raise HTTPException(409, "Confirme a estimativa atual antes de enfileirar.")
            event = connection.execute("""
                SELECT 1 FROM geogrid_budget
                WHERE scope_type = 'event' AND scope_key = %s AND cap_amount_usd > 0
            """, (_EVENT,)).fetchone()
            if not event:
                raise HTTPException(503, "Orçamento do evento Standard manual indisponível.")
            if _permanent_mode():
                _check_intake_budget(_intake_budget(connection, operator), quote["total_usd"])
                approval = {
                    "operator": operator, "batch_id": str(idempotency_key),
                    "total_usd": str(quote["total_usd"]),
                    "requests": {
                        str(uuid5(idempotency_key, str(index))): {
                            "business_id": business_id, "keyword": keyword, "grid_size": size,
                            "spacing_km": spacing, "points": size ** 2,
                            "priority": 2 if body.modality == "priority" else 1,
                            "unit_ceiling": float(quote["unit_cost_usd"]),
                        }
                        for index, (business_id, keyword, size, spacing, _) in enumerate(rows)
                    },
                }
                connection.execute("""
                    INSERT INTO geogrid_manual_standard_batches
                        (batch_id, operator_id, fingerprint, commercial_approval)
                    VALUES (%s, %s, %s, %s)
                """, (idempotency_key, operator, fingerprint, Jsonb(approval)))
            else:
                connection.execute("""
                    INSERT INTO geogrid_manual_standard_batches (batch_id, operator_id, fingerprint)
                    VALUES (%s, %s, %s)
                """, (idempotency_key, operator, fingerprint))
            for index, (business_id, keyword, size, spacing, name) in enumerate(rows):
                request_id = uuid5(idempotency_key, str(index))
                depth_column = ", standard_depth" if body.prospecting_depth == 100 else ""
                depth_value = ", 100" if body.prospecting_depth == 100 else ""
                connection.execute(f"""
                    INSERT INTO geogrid_requests (
                        request_id, idempotency_key, payload_fingerprint, campaign_id,
                        contact_name, company_name, email, whatsapp, city, state,
                        google_maps_url, keyword, consent_at, total_points,
                        manual_business_id, manual_batch_id, grid_size, spacing_km,
                        standard_priority, manual_unit_cost_ceiling_usd{depth_column}
                    ) VALUES (%s,%s,%s,%s,'',%s,'','','','','',%s,now(),%s,%s,%s,%s,%s,%s,%s{depth_value})
                """, (request_id, f"manual-standard:{request_id}", fingerprint, _EVENT, name,
                      keyword, size * size, business_id, idempotency_key, size, spacing,
                      2 if body.modality == "priority" else 1, quote["unit_cost_usd"]))
    except (LiveFinanceError, psycopg.Error) as error:
        raise HTTPException(503, "Fila financeira indisponível.") from error
    return {"batch_id": idempotency_key}


class StandardRecovery(BaseModel):
    request_ids: list[UUID] = Field(default_factory=list, max_length=100)
    business_id: int | None = Field(default=None, gt=0)
    keyword: str | None = Field(default=None, max_length=200)
    modality: Literal["normal", "priority"] | None = None
    start_date: date | None = None
    end_date: date | None = None
    after_id: UUID | None = None
    through_id: UUID | None = None
    limit: int = Field(default=10, ge=1, le=25)
    dry_run: StrictBool = True


@router.post("/recover")
def recover_standard_history(body: StandardRecovery, request: Request):
    operator = _operator(request)
    if not prospecting_storage_approved():
        raise HTTPException(403, "Uso dos dados de prospecção não autorizado.")
    if not body.dry_run and body.through_id is None:
        raise HTTPException(422, "Faça uma prévia antes de importar.")
    if body.start_date and body.end_date and body.start_date >= body.end_date:
        raise HTTPException(422, "A data final exclusiva deve ser posterior à inicial.")
    through = body.through_id
    try:
        with _connect() as connection:
            if through is None:
                latest = connection.execute("""
                    SELECT r.request_id FROM geogrid_requests r
                    JOIN geogrid_manual_standard_batches b ON b.batch_id=r.manual_batch_id
                    WHERE b.operator_id=%s AND r.scan_id IS NOT NULL AND r.status='done'
                    ORDER BY r.request_id DESC LIMIT 1
                """, (operator,)).fetchone()
                through = latest["request_id"] if latest else None
            rows = connection.execute("""
                SELECT r.request_id, r.scan_id FROM geogrid_requests r
                JOIN geogrid_manual_standard_batches b ON b.batch_id = r.manual_batch_id
                WHERE b.operator_id = %(operator)s AND r.scan_id IS NOT NULL AND r.status = 'done'
                  AND (%(ids)s::uuid[] = '{}' OR r.request_id = ANY(%(ids)s::uuid[]))
                  AND (%(business)s::integer IS NULL OR r.manual_business_id = %(business)s)
                  AND (%(keyword)s::text IS NULL OR lower(r.keyword) = lower(%(keyword)s))
                  AND (%(priority)s::integer IS NULL OR r.standard_priority = %(priority)s)
                  AND (%(start)s::date IS NULL OR (r.finished_at AT TIME ZONE 'UTC')::date >= %(start)s)
                  AND (%(end)s::date IS NULL OR (r.finished_at AT TIME ZONE 'UTC')::date < %(end)s)
                  AND (%(after)s::uuid IS NULL OR r.request_id > %(after)s)
                  AND (%(through)s::uuid IS NULL OR r.request_id <= %(through)s)
                ORDER BY r.request_id LIMIT %(limit)s
            """, {"operator": operator, "ids": body.request_ids, "business": body.business_id,
                  "keyword": body.keyword, "priority": {"normal": 1, "priority": 2}.get(body.modality),
                  "start": body.start_date, "end": body.end_date, "after": body.after_id,
                  "through": through, "limit": body.limit + 1}).fetchall()
    except (LiveFinanceError, psycopg.Error) as error:
        raise HTTPException(503, "Fila financeira indisponível.") from error
    items = []
    page = rows[:body.limit]
    for row in page:
        try:
            scan = db.get_external_scan("t2s-landing", row["scan_id"])
        except db.ExternalScanNotFoundError:
            items.append({"request_id": row["request_id"], "reason": "scan_not_found"})
            continue
        items.append({
            "request_id": row["request_id"],
            **prospecting.capture_completed_scan(scan["id"], dry_run=body.dry_run, operator_scope=operator),
        })
    return {"items": items, "through_id": through, "dry_run": body.dry_run,
            "next_after_id": page[-1]["request_id"] if len(rows) > body.limit else None}


@router.get("/{batch_id}")
def read_batch(batch_id: UUID, request: Request):
    operator = _operator(request)
    try:
        with _connect() as connection:
            batch = connection.execute("""
                SELECT batch_id FROM geogrid_manual_standard_batches WHERE batch_id = %s AND operator_id = %s
            """, (batch_id, operator)).fetchone()
            if not batch:
                raise HTTPException(404, "Lote não encontrado.")
            rows = connection.execute("""
                SELECT r.request_id, r.manual_business_id, r.company_name, r.keyword, r.status, r.scan_id, r.total_points,
                       r.budget_reserved_usd, r.actual_cost_usd, r.actual_cost_known,
                       (SELECT count(*) FROM geogrid_tasks t WHERE t.request_id = r.request_id
                        AND t.state IN ('done','no_results','failed')) AS completed_points
                FROM geogrid_requests r WHERE r.manual_batch_id = %s ORDER BY r.created_at, r.request_id
            """, (batch_id,)).fetchall()
            return {"batch_id": batch_id, "researches": rows}
    except (LiveFinanceError, psycopg.Error) as error:
        raise HTTPException(503, "Fila financeira indisponível.") from error


def _owned_scan(batch_id: UUID, request_id: UUID, request: Request) -> dict:
    operator = _operator(request)
    try:
        with _connect() as connection:
            row = connection.execute("""
                SELECT r.scan_id FROM geogrid_requests r
                JOIN geogrid_manual_standard_batches b ON b.batch_id=r.manual_batch_id
                WHERE b.batch_id=%s AND b.operator_id=%s AND r.request_id=%s
            """, (batch_id, operator, request_id)).fetchone()
    except (LiveFinanceError, psycopg.Error) as error:
        raise HTTPException(503, "Fila financeira indisponível.") from error
    if not row or not row["scan_id"]:
        raise HTTPException(404, "Pesquisa indisponível.")
    try:
        return db.get_external_scan("t2s-landing", row["scan_id"])
    except db.ExternalScanNotFoundError as error:
        raise HTTPException(404, "Pesquisa indisponível.") from error


@router.get("/{batch_id}/researches/{request_id}")
def read_research(batch_id: UUID, request_id: UUID, request: Request):
    from .external_api import _public_scan

    return _public_scan(_owned_scan(batch_id, request_id, request))


@router.get("/{batch_id}/researches/{request_id}/pdf")
async def research_pdf(batch_id: UUID, request_id: UUID, request: Request):
    from .server_reports import basic_pdf

    scan = _owned_scan(batch_id, request_id, request)
    if scan["external_status"] not in {"done", "partial"}:
        raise HTTPException(409, "Pesquisa ainda em processamento.")
    return await basic_pdf([scan])


@router.get("/{batch_id}/companies/{business_id}/pdf")
async def consolidated_pdf(batch_id: UUID, business_id: int, request: Request):
    from .server_reports import basic_pdf

    operator = _operator(request)
    try:
        with _connect() as connection:
            rows = connection.execute("""
                SELECT DISTINCT ON (lower(r.keyword)) r.scan_id, r.status, r.keyword
                FROM geogrid_requests r JOIN geogrid_manual_standard_batches b
                    ON b.batch_id = r.manual_batch_id
                WHERE b.batch_id = %s AND b.operator_id = %s AND r.manual_business_id = %s
                ORDER BY lower(r.keyword), r.created_at, r.request_id
            """, (batch_id, operator, business_id)).fetchall()
    except (LiveFinanceError, psycopg.Error) as error:
        raise HTTPException(503, "Fila financeira indisponível.") from error
    if not rows:
        raise HTTPException(404, "Empresa não encontrada no lote.")
    if len(rows) < 3 or any(row["status"] != "done" or not row["scan_id"] for row in rows):
        raise HTTPException(409, "O consolidado requer pelo menos três palavras-chave concluídas.")
    try:
        scans = [db.get_external_scan("t2s-landing", row["scan_id"]) for row in rows]
    except db.ExternalScanNotFoundError as error:
        raise HTTPException(409, "Pesquisa do lote ainda indisponível.") from error
    return await basic_pdf(scans)


def read_worker_claim(request_id: UUID, claim_token: UUID) -> dict | None:
    """Expose only the parameters of the current unexpired worker claim."""
    with _connect() as connection:
        return connection.execute("""
            SELECT manual_business_id, keyword, grid_size, spacing_km
            FROM geogrid_requests
            WHERE request_id = %s AND claim_token = %s AND claim_expires_at > now()
              AND status = 'claimed' AND manual_batch_id IS NOT NULL
        """, (request_id, claim_token)).fetchone()


def verify_standard_depth_callback(scan_id: str, task_id: str, row: int, col: int) -> None:
    try:
        with _connect() as connection:
            match = connection.execute("""
                SELECT 1 FROM geogrid_requests r JOIN geogrid_tasks t USING(request_id)
                WHERE r.scan_id = %s AND t.task_id = %s AND t.row_index = %s AND t.col_index = %s
                  AND r.standard_depth = 100 AND r.standard_depth_v2_authorized
                  AND r.task_post_authorization_count = 1
            """, (scan_id, task_id, row, col)).fetchone()
    except (LiveFinanceError, psycopg.Error) as error:
        raise HTTPException(503, "Fila financeira indisponível.") from error
    if not match:
        raise HTTPException(403, "Standard prospecting result is not authorized")
