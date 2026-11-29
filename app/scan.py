"""Scan orchestration: grid -> fetch each point (rate limited) -> store -> metrics."""
import asyncio
import hashlib
import logging
import os
from collections.abc import Awaitable, Callable

from . import db
from .fetchers.base import Fetcher, FetchStatusError, MAX_RESULTS
from .grid import GridPoint, make_grid, validate_grid
from .matching import find_rank
from .metrics import competitor_leaderboard, scan_coverage, scan_metrics

log = logging.getLogger("geogrid.scan")

MAX_CONSECUTIVE_ERRORS = 5


class SimulatedMapsFetcher:
    """Deterministic, network-free results for isolated commercial-flow tests."""

    provider_id = "simulator"

    def __init__(self, target_name: str):
        self.target_name = target_name

    async def fetch(self, keyword: str, lat: float, lng: float) -> list[dict]:
        signature = f"{keyword}:{lat:.6f}:{lng:.6f}".encode("utf-8")
        target_rank = int(hashlib.sha256(signature).hexdigest()[:4], 16) % 20 + 1
        results = []
        for rank in range(1, 21):
            is_target = rank == target_rank
            results.append(
                {
                    "name": self.target_name if is_target else f"Empresa fictícia {rank}",
                    "cid": None,
                    "place_id": None,
                    "lat": round(lat + rank / 100000, 6),
                    "lng": round(lng - rank / 100000, 6),
                    "rating": 4.0 + (rank % 10) / 10,
                    "reviews": rank * 7,
                    "category": "resultado sintético",
                    "address": "Endereço de teste, Brasil",
                }
            )
        return results

    async def resolve_business(self, query: str) -> dict:
        del query
        raise RuntimeError("The simulation fetcher cannot resolve real businesses")

    async def close(self) -> None:
        return None


def uses_dataforseo() -> bool:
    return os.environ.get("GEOGRID_FETCHER", "playwright").strip().lower() == "dataforseo"


def make_fetcher() -> Fetcher:
    """GEOGRID_FETCHER=playwright (default, free) | dataforseo (needs DATAFORSEO_LOGIN / DATAFORSEO_PASSWORD)."""
    from .fetchers.playwright_maps import PlaywrightMapsFetcher
    browser = PlaywrightMapsFetcher(headless=os.environ.get("GEOGRID_HEADLESS", "1") != "0",
                                    proxy=os.environ.get("GEOGRID_PROXY") or None)
    if uses_dataforseo():
        from .fetchers.dataforseo import DataForSEOFetcher
        return DataForSEOFetcher(resolver=browser)  # browser only resolves businesses
    return browser


def default_concurrency() -> int:
    return int(os.environ.get("GEOGRID_CONCURRENCY", "2"))


def create_scans(biz: dict, keywords: list[str], grid_size: int, spacing_km: float,
                 center: tuple[float, float] | None = None) -> list[int]:
    """Validate once and queue one scan per keyword. Raises ValueError on bad input."""
    keywords = [k.strip() for k in keywords if k.strip()]
    if not keywords:
        raise ValueError("no keywords")
    validate_grid(grid_size, spacing_km)
    lat, lng = center or (biz["lat"], biz["lng"])
    return [db.create_scan(biz["id"], kw, grid_size, spacing_km, lat, lng) for kw in keywords]


async def run_scan(
    scan_id: int,
    fetcher: Fetcher,
    concurrency: int | None = None,
    *,
    paid_fetch: Callable[[GridPoint, str], Awaitable[list[dict]]] | None = None,
) -> None:
    scan = db.get_scan(scan_id, with_points=False)
    target = {
        "cid": scan["business_cid"],
        "place_id": scan.get("business_place_id"),
        "name": scan["business_name"],
    }
    grid = make_grid(scan["center_lat"], scan["center_lng"], scan["grid_size"], scan["spacing_km"])
    sem = asyncio.Semaphore(concurrency or default_concurrency())
    abort = asyncio.Event()
    consecutive_errors = 0
    ok: list[tuple[int | None, list[dict]]] = []

    async def one(point):
        nonlocal consecutive_errors
        async with sem:
            if abort.is_set():
                return
            try:
                results = (
                    await paid_fetch(point, scan["keyword"])
                    if paid_fetch
                    else await fetcher.fetch(scan["keyword"], point.lat, point.lng)
                )
            except FetchStatusError as error:
                log.warning(
                    "point %s,%s returned provider outcome=%s category=%s code=%s",
                    point.row,
                    point.col,
                    error.outcome,
                    error.category,
                    error.api_status_code,
                )
                db.save_point(
                    scan_id,
                    point,
                    None,
                    error.outcome if error.outcome in {"no_results", "pending"} else "error",
                    error.results[:MAX_RESULTS] if paid_fetch and error.results else error.results or None,
                    str(error) if error.outcome == "error" else None,
                    error_category=error.category,
                    api_status_code=error.api_status_code,
                    api_status_message=error.api_status_message,
                )
                if error.outcome == "error":
                    consecutive_errors += 1
                    if error.category in {
                        "authentication_error",
                        "access_denied",
                        "insufficient_balance",
                        "rate_limit",
                        "duplicate_task_limit",
                        "budget_limit",
                        "financial_authorization",
                        "submission_uncertain",
                    } or consecutive_errors >= MAX_CONSECUTIVE_ERRORS:
                        abort.set()
                else:
                    consecutive_errors = 0
                return
            except Exception as e:  # one bad point must not kill the scan
                log.warning("point %s,%s failed: %s", point.row, point.col, e)
                db.save_point(
                    scan_id,
                    point,
                    None,
                    "error",
                    None,
                    str(e)[:300],
                    error_category="technical_error",
                )
                consecutive_errors += 1
                if consecutive_errors >= MAX_CONSECUTIVE_ERRORS:  # most likely blocked; stop hammering Google
                    abort.set()
                return
            consecutive_errors = 0
            if not results:
                db.save_point(
                    scan_id,
                    point,
                    None,
                    "no_results",
                    [],
                    None,
                    error_category="no_results",
                )
                return
            extra = None
            if paid_fetch and len(results) > MAX_RESULTS:
                from .prospecting import prospecting_coordinates_approved, prospecting_storage_approved

                if prospecting_storage_approved():
                    coordinates = prospecting_coordinates_approved()
                    extra = [
                        {key: value for key, value in result.items() if coordinates or key not in {"lat", "lng"}}
                        for result in results[MAX_RESULTS:]
                    ]
                results = results[:MAX_RESULTS]
            rank = find_rank(results, target)
            db.save_point(scan_id, point, rank, "ok", results, None, prospecting_results=extra)
            ok.append((rank, results))

    try:
        outcomes = await asyncio.gather(*(one(p) for p in grid), return_exceptions=True)
        for outcome in outcomes:
            if isinstance(outcome, BaseException):
                raise outcome
    except Exception as e:  # unexpected (DB etc.)
        db.finish_scan(scan_id, "failed", None, None, str(e)[:300])
        raise
    points = db.get_scan(scan_id).get("points", [])
    metrics = scan_metrics([rank for rank, _ in ok])
    metrics.update(scan_coverage(points, len(grid)))
    metrics["errors"] = metrics["failed_points"]
    if (
        not ok
        and metrics["no_results_points"] == 0
        and metrics["failed_points"] > 0
    ):
        db.finish_scan(scan_id, "failed", metrics, None, "every point failed")
    else:
        db.finish_scan(
            scan_id,
            "done",
            metrics,
            competitor_leaderboard([res for _, res in ok]),
        )


def compare(scan: dict, prev: dict) -> dict:
    """Metric deltas and the previous rank of every point, vs. an earlier scan of the same grid."""
    def delta(k):
        a, b = (scan["metrics"] or {}).get(k), (prev["metrics"] or {}).get(k)
        return None if a is None or b is None else round(a - b, 2)
    return {
        "previous_scan_id": prev["id"],
        "previous_created": prev["created"],
        "metrics": {k: delta(k) for k in ("arp", "atrp", "solv", "found_pct")},
        "points": {f'{p["row"]},{p["col"]}': p["rank"] for p in prev.get("points", []) if p["status"] == "ok"},
    }
