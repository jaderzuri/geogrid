"""Protected Basic A4 reports composed from stored scan points."""

import asyncio
import fcntl
import hashlib
import json
import os
import tempfile
from contextlib import asynccontextmanager
from typing import Literal
from urllib.parse import urlsplit

from fastapi import HTTPException, Response
from playwright.async_api import Error as BrowserError, async_playwright

from .config.branding import BRANDING
from .report_content import report_section
from .config.maps import map_commercial_blocker, map_settings

_RENDER_WAIT = 5
_MAX_PENDING = 4
_inflight: dict[tuple, asyncio.Task] = {}


def _busy() -> HTTPException:
    return HTTPException(503, "Relatório ocupado. Tente novamente em instantes.",
                         headers={"Retry-After": "5"})


@asynccontextmanager
async def _renderer_slot():
    # All FastAPI workers in this container share the advisory file lock.
    path = os.path.join(tempfile.gettempdir(), "geogrid-pdf-render.lock")
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                await asyncio.sleep(0.1)
        yield
    finally:
        os.close(fd)


async def _bounded_render(scans, mode, orientation):
    async with _renderer_admission():
        return await _render_pdf(scans, mode, orientation)


@asynccontextmanager
async def _renderer_admission():
    slot = _renderer_slot()
    try:
        async with asyncio.timeout(_RENDER_WAIT):
            await slot.__aenter__()
    except TimeoutError as error:
        raise _busy() from error
    try:
        yield
    finally:
        await slot.__aexit__(None, None, None)


def _remove_render(key, task):
    if _inflight.get(key) is task:
        _inflight.pop(key)
    if not task.cancelled():
        task.exception()  # Consume failures even if all HTTP clients disconnected.

_STYLE = "https://tiles.openfreemap.org/styles/liberty"
_JS = "https://cdn.jsdelivr.net/npm/maplibre-gl@4.7.1/dist/maplibre-gl.js"
_CSS = "https://cdn.jsdelivr.net/npm/maplibre-gl@4.7.1/dist/maplibre-gl.css"


def _report_html(scans: list[dict], mode: str = "basic", orientation: str = "portrait") -> str:
    from . import db
    from .main import analyze_stored_scan
    from .metrics import scan_metrics
    from .scan import compare

    sections = []
    maps = []
    for index, scan in enumerate(scans):
        points = scan["points"]
        analysis = {"metrics": scan_metrics([point["rank"] for point in points if point["status"] == "ok"])}
        comparison = None
        if mode == "advanced" and "id" in scan:
            analysis = analyze_stored_scan(scan)
            previous_id = db.previous_scan_id(scan)
            previous = db.get_scan(previous_id) if previous_id else None
            if previous and all(
                previous.get(field) == scan.get(field)
                for field in ("center_lat", "center_lng", "result_provider", "total")
            ):
                comparison = compare(scan, previous)
        business = db.get_business(scan["business_id"]) if scan.get("business_id") else None
        if business and business.get("address"):
            scan = {**scan, "business_address": business["address"]}
        sections.append(report_section(scan, index, mode, analysis, comparison))
        maps.append([{key: point[key] for key in ("lat", "lng", "rank", "status")} for point in points])
    intro = ""
    if len(scans) > 1:
        intro = '<p class="context">Relatório consolidado · as palavras-chave são apresentadas separadamente.</p>'
    data = json.dumps(maps, allow_nan=False).replace("<", "\\u003c")
    return f"""<!doctype html><html lang="pt-BR"><meta charset="utf-8"><title>Diagnóstico Smart Grid by ZURI</title>
      <link rel="stylesheet" href="{_CSS}" crossorigin="anonymous"
        integrity="sha384-MinO0mNliZ3vwppuPOUnGa+iq619pfMhLVUXfC4LHwSCvF9H+6P/KO4Q7qBOYV5V">
      <script src="{_JS}" crossorigin="anonymous"
        integrity="sha384-SYKAG6cglRMN0RVvhNeBY0r3FYKNOJtznwA0v7B5Vp9tr31xAHsZC0DqkQ/pZDmj"></script>
      <style>
        @page {{ size: A4 {orientation}; margin: 12mm; }}
        * {{ box-sizing: border-box; }}
        body {{ font: 13px/1.32 Arial, sans-serif; color: #233021; margin: 0; }}
        main {{ width: {702 if orientation == "portrait" else 1010}px; }}
        .sheet + .sheet {{ break-before: page; }}
        header {{ display:flex; align-items:center; justify-content:space-between; gap:16px;
                  border-bottom:2px solid #00aeef; padding-bottom:4px; }}
        header img {{ width:148px; height:auto; flex:none; }}
        header span {{ text-align:right; overflow-wrap:anywhere; }}
        header span, .context, .credit, footer {{ color:#4c5949; }}
        h1 {{ font-size:26px; line-height:1.12; margin:12px 0 3px; }}
        h2 {{ font-size:19px; color:{BRANDING.report_accent}; margin:6px 0; overflow-wrap:anywhere; }}
        h3 {{ font-size:14px; margin:8px 0 2px; }}
        p, ol {{ margin:4px 0 6px; }}
        ol {{ padding-left:19px; }}
        .cards {{ display:flex; gap:7px; margin:8px 0; }}
        .card {{ flex:1; border:1px solid #dce0d8; border-top:3px solid {BRANDING.report_accent}; padding:5px 7px; min-height:60px; }}
        .card strong {{ display:block; font-size:19px; }}
        .card small {{ display:block; font-size:10px; }}
        .map {{ width:100%; height:{405 if orientation == "portrait" else 250}px; border:1px solid #b8c4b4; break-inside:avoid; }}
        .legend {{ display:flex; flex-wrap:wrap; gap:3px 10px; font-size:10px; }}
        .credit, footer {{ font-size:10px; }}
        .credit a {{ color:inherit; }}
        .rank {{ width:22px; height:22px; border-radius:50%; text-align:center;
                 line-height:20px; font-size:11px; border:1px solid white; font-weight:bold; background:#e5e7eb; }}
        aside {{ display:flow-root; padding:5px 8px; background:#edf1e7; break-inside:avoid; font-size:11px; line-height:1.2; }}
        aside p {{ margin:2px 0; }}
        .qr {{ float:right; margin-left:10px; }}
        .qr img {{ display:block; width:64px; }}
        .whatsapp {{ color:#17442e; font-weight:bold; }}
        footer {{ border-top:1px solid #00aeef; margin-top:8px; padding-top:4px; text-align:center; break-inside:avoid; }}
        footer a {{ color:#1155aa; }}
        .report-source {{ margin-bottom:3px; }}
        table {{ width:100%; table-layout:fixed; border-collapse:collapse; font-size:11px; }}
        th, td {{ padding:5px 8px; border-bottom:1px solid #dce0d8; text-align:left;
                  vertical-align:top; overflow-wrap:anywhere; }}
        th {{ background:#edf1e7; }}
        tr:nth-child(even) td {{ background:#f7f8f5; }}
        th:nth-child(2), th:nth-child(3), td:nth-child(2), td:nth-child(3) {{ text-align:right; white-space:nowrap; }}
        .rival-name {{ width:30%; }}
        .rival-metric {{ width:12%; }}
        .rival-contact {{ width:46%; }}
        .landscape h1 {{ margin-top:7px; }}
        .landscape h3 {{ margin-top:5px; }}
        .landscape p, .landscape ol {{ margin:2px 0 4px; }}
        .landscape .cards {{ margin:5px 0; }}
        .landscape .card {{ min-height:54px; }}
        .landscape .executive, .landscape .next-steps {{ display:grid; grid-template-columns:1fr 1fr; gap:16px; }}
        .landscape .next-steps {{ grid-template-columns:3fr 2fr; align-items:end; }}
        .landscape .next-steps p {{ font-size:12px; }}
        .landscape .map {{ height:235px; }}
        .landscape header img {{ width:132px; }}
        .landscape footer {{ font-size:9.5px; line-height:1.16; }}
        .landscape th, .landscape td {{ padding-block:2px; }}
        tr {{ break-inside:avoid; }}
      </style>
      <main class="{orientation}">{intro}{"".join(sections)}</main>
      <script>
        window.reportReady = false;
        window.reportFailed = false;
        const groups = {data};
        (async () => {{
          await document.fonts.ready;
          for (const [i, points] of groups.entries()) {{
            await new Promise((resolve, reject) => {{
              const markers = [];
              const map = new maplibregl.Map({{
                container: "map-" + i, style: "{_STYLE}", interactive: false,
                attributionControl: false, preserveDrawingBuffer: true,
                center: [points[0].lng, points[0].lat],
              }});
              map.getCanvas().addEventListener("webglcontextlost", () => {{ window.reportFailed = true; reject(Error("WebGL unavailable")); }});
              map.on("error", () => {{ window.reportFailed = true; reject(Error("Basemap unavailable")); }});
              const bounds = new maplibregl.LngLatBounds();
              for (const point of points) {{
                const coord = [point.lng, point.lat];
                bounds.extend(coord);
                const mark = document.createElement("div");
                mark.className = "rank";
                markers.push(mark);
                if (points.length >= 81) {{
                  mark.style.width = "17px";
                  mark.style.height = "17px";
                  mark.style.lineHeight = "15px";
                  mark.style.fontSize = "9px";
                }}
                mark.textContent = point.status === "ok" ? (point.rank ?? "20+")
                  : point.status === "no_results" ? "Ø" : point.status === "pending" ? "…" : "!";
                if (point.status === "ok") {{
                  mark.style.background = point.rank == null ? "#ef7777" : point.rank <= 3 ? "#6ad393"
                    : point.rank <= 10 ? "#ffdf71" : "#ffae68";
                }}
                new maplibregl.Marker({{element: mark}}).setLngLat(coord).addTo(map);
              }}
              map.fitBounds(bounds, {{padding: 34, animate: false, maxZoom: 17}});
              map.on("idle", () => {{
                if (!map.isStyleLoaded() || !map.areTilesLoaded() || map.isMoving()) return;
                const frame = map.getContainer().getBoundingClientRect();
                const boxes = markers.map(mark => mark.getBoundingClientRect());
                const clipped = boxes.some(box => box.left < frame.left || box.right > frame.right ||
                  box.top < frame.top || box.bottom > frame.bottom);
                const overlapping = boxes.some((box, index) => boxes.slice(index + 1).some(other =>
                  box.left < other.right && box.right > other.left && box.top < other.bottom && box.bottom > other.top));
                const hasCartography = map.queryRenderedFeatures().some(feature => feature.source);
                if (clipped || overlapping || !hasCartography) {{
                  window.reportFailed = true;
                  reject(Error("Cartography or grid outside printable area"));
                }} else resolve();
              }});
            }});
          }}
          window.reportReady = true;
        }})().catch(() => {{ window.reportFailed = true; }});
      </script></html>"""


async def basic_pdf(scans: list[dict]) -> Response:
    return await professional_pdf(scans)


async def professional_pdf(
    scans: list[dict], *, mode: Literal["basic", "advanced"] = "basic",
    orientation: Literal["portrait", "landscape"] = "portrait",
) -> Response:
    if mode not in {"basic", "advanced"} or orientation not in {"portrait", "landscape"}:
        raise HTTPException(422, "Formato de relatório inválido.")
    if mode == "basic" and orientation != "portrait":
        raise HTTPException(422, "O relatório Basic usa A4 retrato.")
    if map_settings() != ("openfreemap", _STYLE) or map_commercial_blocker():
        raise HTTPException(503, "A cartografia Liberty precisa estar configurada e aprovada.")
    if not scans or any(
        not scan.get("finished") or scan["status"] not in {"done", "partial"}
        or not scan["points"] or len(scan["points"]) != scan["total"]
        for scan in scans
    ):
        raise HTTPException(409, "A pesquisa ainda não possui grade concluída para relatório.")
    for scan in scans:
        coordinates = {(point.get("lat"), point.get("lng")) for point in scan["points"]}
        if (
            len(coordinates) != scan["grid_size"] ** 2
            or any(not isinstance(lat, (int, float)) or not isinstance(lng, (int, float))
                   or not (-90 <= lat <= 90 and -180 <= lng <= 180) for lat, lng in coordinates)
        ):
            raise HTTPException(409, "A pesquisa não possui uma grade geográfica integral.")
    # Callers authorize the specific snapshot before reaching this renderer.
    # Coalesce only identical in-flight work. Completed documents are never cached.
    payload = json.dumps(scans, ensure_ascii=False, sort_keys=True, default=str).encode()
    key = (asyncio.get_running_loop(), mode, orientation, hashlib.sha256(payload).digest())
    task = _inflight.get(key)
    if task is None:
        if len(_inflight) >= _MAX_PENDING:
            raise _busy()
        task = asyncio.create_task(_bounded_render(scans, mode, orientation))
        _inflight[key] = task
        task.add_done_callback(lambda finished: _remove_render(key, finished))
    pdf = await asyncio.shield(task)
    return Response(pdf, media_type="application/pdf", headers={
        "Cache-Control": "private, no-store",
        "Content-Disposition": 'inline; filename="relatorio-smart-grid.pdf"',
    })


async def _render_pdf(scans, mode, orientation) -> bytes:
    try:
        async with asyncio.timeout(30), async_playwright() as engine:
            async with await engine.chromium.launch(args=["--enable-unsafe-swiftshader"]) as browser:
                page = await browser.new_page(viewport={"width": 1080 if orientation == "landscape" else 760, "height": 960})
                async def allow_report_assets(route):
                    url = route.request.url
                    parsed = urlsplit(url)
                    if url in {_JS, _CSS} or (
                        parsed.scheme == "https" and parsed.netloc == "tiles.openfreemap.org"
                    ):
                        await route.fallback()
                    else:
                        await route.abort()

                await page.route("**/*", allow_report_assets)
                await page.emulate_media(media="print")
                html = await asyncio.to_thread(_report_html, scans, mode, orientation)
                await page.set_content(html, wait_until="domcontentloaded", timeout=15000)
                await page.wait_for_function("window.reportReady || window.reportFailed", timeout=18000)
                if await page.evaluate("window.reportFailed"):
                    raise HTTPException(503, "Liberty não carregou integralmente.")
                pdf = await page.pdf(format="A4", prefer_css_page_size=True, print_background=True, display_header_footer=False)
                if await page.evaluate("window.reportFailed"):
                    raise HTTPException(503, "A cartografia falhou durante a captura.")
    except (BrowserError, TimeoutError, ValueError) as error:
        raise HTTPException(503, "Não foi possível renderizar integralmente o relatório Liberty.") from error
    return pdf
