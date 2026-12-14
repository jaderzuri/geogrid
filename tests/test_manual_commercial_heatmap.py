"""Browser contract for the 3×3 commercial heatmap with synthetic data."""

import os
from pathlib import Path

import pytest
from playwright.async_api import async_playwright


@pytest.mark.asyncio
async def test_manual_heatmap_3x3():
    filenames = {
        "/": ("commercial-admin.html", "text/html"),
        "/static/commercial-admin.js": ("commercial-admin.js", "application/javascript"),
        "/static/commercial-admin.css": ("commercial-admin.css", "text/css"),
    }
    statuses = [("ok", 1), ("ok", 6), ("ok", 15), ("ok", None), ("no_results", None),
                ("error", None), ("ok", 3), ("ok", 10), ("ok", 20)]
    api = "/api/commercial/admin"
    standard = f"{api}/standard-scans"
    fixtures = {
        f"{api}/session": {"operator_id": "fixture"},
        f"{api}/leads": {"items": []},
        "/api/businesses": [{"id": 1, "name": "Empresa sintética"}],
        standard: {"batches": [{"batch_id": "fixture-batch", "created_at": "2026-12-14T12:00:00Z"}]},
        f"{standard}/fixture-batch": {"batch_id": "fixture-batch", "researches": [{
            "request_id": "fixture-request", "manual_business_id": 1, "company_name": "Empresa sintética",
            "keyword": "Pesquisa sintética", "status": "done", "scan_id": "fixture-scan",
            "completed_points": 9, "total_points": 9,
        }]},
        f"{standard}/fixture-batch/researches/fixture-request": {
            "keyword": "Pesquisa sintética", "grid_size": 3, "total": 9,
            "points": [{"row": i // 3, "col": i % 3, "rank": rank, "status": status}
                       for i, (status, rank) in enumerate(statuses)],
        },
    }

    async def serve(route):
        path = route.request.url.removeprefix("https://fixture.test").split("?", 1)[0]
        if path in filenames:
            filename, content_type = filenames[path]
            await route.fulfill(path=Path("app/static") / filename, content_type=content_type)
        elif path in fixtures:
            await route.fulfill(json=fixtures[path])
        else:
            await route.abort()

    async with async_playwright() as engine:
        async with await engine.chromium.launch() as browser:
            page = await browser.new_page(viewport={"width": 960, "height": 940})
            await page.route("**/*", serve)
            await page.goto("https://fixture.test/")
            await page.get_by_text("Pesquisas manuais", exact=True).click()
            history = page.locator("#standard-history")
            await history.locator('option[value="fixture-batch"]').wait_for(state="attached")
            await history.select_option("fixture-batch")
            await page.get_by_role("button", name="Ver grade").click()
            cells = page.locator(".standard-heatmap > span")
            assert await cells.all_text_contents() == [
                "1", "6", "15", "Fora do Top 20", "Sem resultado", "Erro", "3", "10", "20"
            ]
            assert await cells.evaluate_all("(cells) => cells.map(cell => cell.dataset.rank)") == [
                "top", "mid", "low", "outside", "none", "none", "top", "mid", "low"
            ]
            evidence = os.environ.get("GEOGRID_TEST_PDF_EVIDENCE")
            if evidence:
                await page.locator("#standard-heatmap").screenshot(
                    path=Path(evidence) / "manual-heatmap-3x3.png"
                )
