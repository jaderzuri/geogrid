import os
from pathlib import Path

import pytest
from fastapi import HTTPException
from playwright.async_api import Browser

from app import server_reports
from app.grid import make_grid


def example_scan(keyword, grid_size=7):
    return {
        "business_name": "Empresa <fixture>", "keyword": keyword,
        "status": "done", "finished": "2026-11-28", "grid_size": grid_size,
        "created": "2026-11-27T23:30:00-03:00", "result_provider": "dataforseo_live",
        "spacing_km": 1, "total": grid_size ** 2,
        "points": [
            {"lat": point.lat, "lng": point.lng, "rank": (point.row % 7) + 1, "status": "ok"}
            for point in make_grid(-23.5, -46.6, grid_size, 1)
        ],
    }


def test_consolidated_report_escapes_data_and_has_separate_maps():
    html = server_reports._report_html([example_scan(text) for text in ("café", "pães", "<script>")])
    assert all(f'id="map-{index}"' in html for index in range(3))
    assert "&lt;script&gt;" in html and "Empresa &lt;fixture&gt;" in html
    assert "A4 portrait" in html
    assert "fitBounds(bounds" in html


@pytest.mark.asyncio
async def test_pdf_gate_blocks_without_cartography_review(monkeypatch):
    monkeypatch.delenv("GEOGRID_MAP_PROVIDER_COMMERCIAL_USE_APPROVED", raising=False)
    with pytest.raises(HTTPException) as error:
        await server_reports.basic_pdf([example_scan("padaria")])
    assert error.value.status_code == 503


@pytest.mark.asyncio
async def test_chromium_report_with_offline_cartography(monkeypatch, tmp_path):
    assets = os.environ.get("GEOGRID_TEST_MAPLIBRE_ASSETS")
    if not assets:
        pytest.skip("requires the pinned MapLibre JS/CSS assets")
    monkeypatch.setenv("GEOGRID_MAP_PROVIDER", "openfreemap")
    monkeypatch.setenv("GEOGRID_MAP_PROVIDER_COMMERCIAL_USE_APPROVED", "true")
    monkeypatch.delenv("GEOGRID_REPORT_WHATSAPP_URL", raising=False)
    new_page = Browser.new_page
    disable_webgl = False
    style = {
        "version": 8,
        "sources": {"local": {"type": "geojson", "data": {
            "type": "Feature", "properties": {},
            "geometry": {"type": "Polygon", "coordinates": [[
                [-48, -25], [-45, -25], [-45, -22], [-48, -22], [-48, -25],
            ]]},
        }}},
        "layers": [{"id": "land", "type": "fill", "source": "local", "paint": {"fill-color": "#dce9e3"}}],
    }

    async def page_with_fixture(browser, **options):
        page = await new_page(browser, **options)

        async def asset(route):
            url = route.request.url
            headers = {"access-control-allow-origin": "*"}
            if url == server_reports._STYLE:
                await route.fulfill(json=style, headers=headers)
            elif url in {server_reports._JS, server_reports._CSS}:
                await route.fulfill(path=Path(assets) / url.split("/")[-1], headers=headers)
            else:
                await route.abort()

        await page.route("**/*", asset)
        if disable_webgl:
            await page.evaluate("""() => {
                const original = HTMLCanvasElement.prototype.getContext;
                HTMLCanvasElement.prototype.getContext = function (type, ...options) {
                    return type.includes("webgl") ? null : original.call(this, type, ...options);
                };
            }""")
        return page

    monkeypatch.setattr(Browser, "new_page", page_with_fixture)
    from app import db

    monkeypatch.setattr(db, "DB_PATH", tmp_path / "sample-scan.db")
    db.init_db()
    business_id = db.upsert_business({
        "name": "Agência ZURI — amostra sintética", "cid": "zuri-fixture",
        "lat": -23.5, "lng": -46.6, "category": "Marketing",
    })
    scan_id = db.create_scan(business_id, "agência de marketing digital", 3, 1, -23.5, -46.6)
    ranks = [7, 9, 10, 12, None, None, None, None, None]
    for point, rank in zip(make_grid(-23.5, -46.6, 3, 1), ranks):
        competitors = [{"cid": f"fixture-{i}", "name": f"Concorrente simulado {i}", "category": "Marketing"}
                       for i in range(1, 21)]
        if rank:
            competitors[rank - 1] = {"cid": "zuri-fixture", "name": "Agência ZURI", "category": "Marketing"}
        db.save_point(scan_id, point, rank, "ok", competitors, None)
    db.finish_scan(scan_id, "done", {"arp": 9.5, "atrp": 15.89, "solv": 0, "found_pct": 44.4}, [
        {"cid": "fixture-1", "name": "Concorrente simulado 1", "solv": 100, "found_pct": 100},
    ])
    db.set_scan_result_provider(scan_id, "dataforseo_live")
    sample = db.get_scan(scan_id)
    rivals = [
        {"cid": f"long-{index}", "name": f"Concorrente {index} — Consultoria em Marketing Digital e Comunicação Empresarial",
         "solv": 100, "found_pct": 100}
        for index in range(1, 6)
    ]
    observations = [
        {"cid": rival["cid"], "name": rival["name"], "category": "Agência de publicidade, comunicação e marketing digital",
         "url": f"https://concorrente-{index}.example/servicos/marketing-digital-empresarial",
         "phone": "+55 (11) 4000-0000"}
        for index, rival in enumerate(rivals, start=1)
    ]

    for name, size, mode, orientation, expected_pages in (
        ("basico-3x3", 3, "basic", "portrait", 1),
        ("basico-5x5", 5, "basic", "portrait", 1),
        ("basico-7x7", 7, "basic", "portrait", 1),
        ("basico-9x9", 9, "basic", "portrait", 1),
        ("advanced-retrato", 3, "advanced", "portrait", 2),
        ("advanced-paisagem", 9, "advanced", "landscape", 2),
    ):
        scan = sample if size == 3 else example_scan("agência de marketing digital", size)
        if mode == "advanced":
            scan = {**scan, "competitors": rivals, "points": [
                {**point, "results": observations} for point in scan["points"]
            ]}
        response = await server_reports.professional_pdf(
            [scan],
            mode=mode, orientation=orientation,
        )
        assert response.body.startswith(b"%PDF")
        assert response.headers["cache-control"] == "private, no-store"
        evidence = os.environ.get("GEOGRID_TEST_PDF_EVIDENCE")
        (Path(evidence) if evidence else tmp_path).joinpath(f"{name}.pdf").write_bytes(response.body)
        assert response.body.count(b"/Type /Page\n") == expected_pages, name
        assert b"https://wa.me/5511996919411" in response.body


    style["sources"]["bad"] = {
        "type": "raster", "tiles": ["https://tiles.openfreemap.org/test/{z}/{x}/{y}.png"],
        "tileSize": 256,
    }
    style["layers"].append({"id": "bad", "type": "raster", "source": "bad"})
    with pytest.raises(HTTPException) as error:
        await server_reports.basic_pdf([example_scan("Falha de tile")])
    assert error.value.status_code == 503
    style["sources"].pop("bad")
    style["layers"].pop()
    source_layer = style["layers"].pop()
    with pytest.raises(HTTPException) as error:
        await server_reports.basic_pdf([example_scan("Sem cartografia desenhada")])
    assert error.value.status_code == 503
    style["layers"].append(source_layer)
    disable_webgl = True
    with pytest.raises(HTTPException) as error:
        await server_reports.basic_pdf([example_scan("Falha WebGL")])
    assert error.value.status_code == 503


def test_executive_reports_use_observed_data_and_validate_qr(monkeypatch):
    scan = example_scan("agência de marketing digital", 3)
    scan["business_name"] = "Agência ZURI — fixture 34"
    for point, rank in zip(scan["points"], [7, 9, 10, 12, None, None, None, None, None]):
        point["rank"] = rank
    monkeypatch.setenv("GEOGRID_REPORT_WHATSAPP_URL", "https://wa.me/5511996919411")
    html = server_reports._report_html([scan])
    assert "A empresa apareceu em 4 de 9 pontos com ranking válido" in html
    assert "Fonte: resultados do Google Maps via Smart Grid ZURI | Pesquisa: 27/11/2026" in html
    assert 'alt="ZURI Smartech" src="data:image/png;base64,' in html
    assert "WhatsApp +55 (11) 99691-9411" in html
    assert "20 principais concorrentes no Google Maps" in html
    assert "reunião estratégica gratuita com a ZURI" in html
    assert "38.597.255/0001-56" in html
    advanced = server_reports._report_html([{**scan, "result_provider": "dataforseo_standard"}], mode="advanced")
    assert advanced.count("resultados do Google Maps via Smart Grid ZURI") == 2
    assert "DataForSEO Live" not in advanced
    assert "Top 3 em 0" in html
    assert "15,89" in html and "9,5" in html
    assert 'href="https://wa.me/5511996919411"' in html and "data:image/svg+xml;base64," in html
    monkeypatch.setenv("GEOGRID_REPORT_WHATSAPP_URL", "https://invalid.example/call")
    assert 'class="qr"' not in server_reports._report_html([scan])
    for point in scan["points"]:
        point.update(status="no_results", rank=None)
    assert "A cobertura de dados limita a conclusão" in server_reports._report_html([scan])


def test_operator_pdf_requires_admin_and_preserves_requested_mode(tmp_path, monkeypatch):
    from fastapi import Response
    from fastapi.testclient import TestClient
    from app import db, main

    monkeypatch.setattr(db, "DB_PATH", tmp_path / "pdf-auth.db")
    monkeypatch.setenv("GEOGRID_COMMERCE_OPERATOR_TOKEN", "t" * 40)
    monkeypatch.setenv("GEOGRID_COMMERCE_OPERATOR_IDS", "operator.test")

    async def report(scans, *, mode, orientation):
        assert scans[0]["id"] == scan_id
        assert (mode, orientation) == ("advanced", "landscape")
        return Response(b"%PDF fixture", media_type="application/pdf")

    monkeypatch.setattr(server_reports, "professional_pdf", report)
    with TestClient(main.app, base_url="https://testserver") as client:
        business = db.upsert_business({"name": "Fixture", "lat": 0, "lng": 0})
        scan_id = db.create_scan(business, "fixture", 3, 1, 0, 0)
        endpoint = f"/api/commercial/admin/scans/{scan_id}/pdf?mode=advanced&orientation=landscape"
        assert client.get(endpoint).status_code == 401
        assert client.post("/api/commercial/admin/login", json={
            "operator_id": "operator.test", "operator_token": "t" * 40,
        }).status_code == 200
        assert client.get(endpoint).headers["content-type"] == "application/pdf"


@pytest.mark.asyncio
async def test_render_limit_and_incomplete_grid_fail_before_launch(monkeypatch):
    monkeypatch.setenv("GEOGRID_MAP_PROVIDER", "openfreemap")
    monkeypatch.setenv("GEOGRID_MAP_PROVIDER_COMMERCIAL_USE_APPROVED", "true")
    scan = example_scan("grade", 3)
    scan["points"][1].update(lat=scan["points"][0]["lat"], lng=scan["points"][0]["lng"])
    with pytest.raises(HTTPException) as error:
        await server_reports.basic_pdf([scan])
    assert error.value.status_code == 409
    monkeypatch.setattr(server_reports, "_RENDER_WAIT", 0.01)
    async with server_reports._renderer_slot():
        with pytest.raises(HTTPException) as error:
            await server_reports.basic_pdf([example_scan("grade", 3)])
        assert error.value.status_code == 503


@pytest.mark.asyncio
async def test_inflight_pdf_coalesces_and_separate_jobs_are_bounded(monkeypatch):
    import asyncio

    monkeypatch.setenv("GEOGRID_MAP_PROVIDER", "openfreemap")
    monkeypatch.setenv("GEOGRID_MAP_PROVIDER_COMMERCIAL_USE_APPROVED", "true")
    monkeypatch.setattr(server_reports, "_RENDER_WAIT", 0.02)
    started = asyncio.Event()
    release = asyncio.Event()
    renders = []

    async def render(scans, mode, orientation):
        keyword = scans[0]["keyword"]
        renders.append(keyword)
        started.set()
        if keyword == "primeiro":
            await release.wait()
            return b"%PDF-first"
        if keyword == "falha":
            raise HTTPException(503, "falha simulada")
        return b"%PDF-next"

    monkeypatch.setattr(server_reports, "_render_pdf", render)
    first = asyncio.create_task(server_reports.basic_pdf([example_scan("primeiro", 3)]))
    await started.wait()
    same = asyncio.create_task(server_reports.basic_pdf([example_scan("primeiro", 3)]))
    with pytest.raises(HTTPException) as busy:
        await server_reports.basic_pdf([example_scan("outro", 3)])
    assert busy.value.headers["Retry-After"] == "5"
    first.cancel()
    with pytest.raises(asyncio.CancelledError):
        await first
    release.set()
    assert (await same).body == b"%PDF-first"
    assert renders == ["primeiro"]
    with pytest.raises(HTTPException):
        await server_reports.basic_pdf([example_scan("falha", 3)])
    assert (await server_reports.basic_pdf([example_scan("próximo", 3)])).body == b"%PDF-next"


@pytest.mark.asyncio
async def test_renderer_lock_coordinates_processes(tmp_path, monkeypatch):
    import asyncio
    import sys

    monkeypatch.setattr(server_reports.tempfile, "gettempdir", lambda: str(tmp_path))
    fixture = """
import fcntl, sys
with open(sys.argv[1], 'w') as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    print('ready', flush=True)
    sys.stdin.readline()
"""
    worker = await asyncio.create_subprocess_exec(
        sys.executable, "-c", fixture, str(tmp_path / "geogrid-pdf-render.lock"),
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
    )
    try:
        assert await asyncio.wait_for(worker.stdout.readline(), 5) == b"ready\n"
        monkeypatch.setattr(server_reports, "_RENDER_WAIT", 0.1)
        with pytest.raises(HTTPException, match="ocupado"):
            async with server_reports._renderer_admission():
                pass
    finally:
        worker.stdin.close()
        await asyncio.wait_for(worker.wait(), 5)
    async with server_reports._renderer_admission():
        assert worker.returncode == 0
