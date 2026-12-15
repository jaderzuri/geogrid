import pytest
from fastapi.testclient import TestClient
from playwright.async_api import async_playwright

from app.main import app


def test_research_shell_does_not_expand_framing_or_admin_access(monkeypatch):
    monkeypatch.setenv("GEOGRID_COMMERCE_OPERATOR_TOKEN", "x" * 40)
    client = TestClient(app, base_url="https://fixture.test")
    home = client.get("/")
    assert "Pesquisa Comercial 3×3" in home.text
    assert 'id="bizForm"' in home.text
    assert 'id="gridSize"' in home.text
    legacy = client.get("/api/commercial/admin")
    embedded = client.get("/api/commercial/admin/research-3x3")
    assert "frame-ancestors 'none'" in legacy.headers["content-security-policy"]
    assert "frame-ancestors 'self'" in embedded.headers["content-security-policy"]
    assert embedded.headers["cache-control"] == "no-store"
    assert 'class="commercial-embedded"' not in legacy.text
    assert 'class="commercial-embedded"' in embedded.text
    api = "/api/commercial/admin/standard-scans"
    assert client.get(api).status_code == 401
    assert client.post(api + "/quote", json={"companies": []}, headers={
        "X-GeoGrid-Manual": "1", "X-GeoGrid-Main": "1",
    }).status_code == 401


@pytest.mark.asyncio
async def test_phase_2a_panel_access_timeout_and_receipt_recovery():
    client = TestClient(app, base_url="https://fixture.test")
    api = "/api/commercial/admin"
    standard = f"{api}/standard-scans"
    logged_in = False
    expired = False
    attempts = []
    batches = []
    research = {
        "request_id": "fixture-request", "manual_business_id": 1, "company_name": "Empresa sintética",
        "keyword": "Pesquisa sintética", "status": "done", "scan_id": "fixture-scan",
        "completed_points": 9, "total_points": 9,
    }

    pdf_attempts = []

    async def serve(route):
        nonlocal logged_in
        path = route.request.url.removeprefix("https://fixture.test").split("?", 1)[0]
        if path == "/" or path.startswith("/static/") or path == f"{api}/research-3x3":
            response = client.get(path)
            await route.fulfill(status=response.status_code, headers=dict(response.headers), body=response.content)
        elif path == f"{api}/session":
            await route.fulfill(status=200 if logged_in else 401, json={"operator_id": "fixture"})
        elif path == f"{api}/login":
            logged_in = True
            await route.fulfill(json={"operator_id": "fixture"})
        elif path == "/api/businesses":
            await route.fulfill(json=[{"id": 1, "name": "Empresa sintética"}])
        elif path == f"{standard}/quote":
            assert route.request.headers["x-geogrid-main"] == "1"
            assert route.request.headers["x-geogrid-manual"] == "1"
            body = route.request.post_data_json
            assert body["modality"] == "normal" and body["companies"][0]["grid_size"] == 3
            if expired:
                await route.fulfill(status=401, json={"detail": "Sessão expirada"})
            else:
                await route.fulfill(json={"researches": 1, "queries": 9, "enabled": True, "total_usd": "0.009000"})
        elif path == standard and route.request.method == "POST":
            attempts.append((route.request.headers["idempotency-key"], route.request.post_data_json))
            assert attempts[-1][1]["approved_total_usd"] == "0.009000"
            if len(attempts) == 1:
                batches.append({"batch_id": "fixture-batch", "created_at": "2026-12-14T12:00:00Z"})
                await route.abort("timedout")
            else:
                assert attempts[-1] == attempts[0]
                await route.fulfill(status=202, json={"batch_id": "fixture-batch"})
        elif path == standard:
            await route.fulfill(json={"batches": batches})
        elif path == f"{standard}/fixture-batch":
            await route.fulfill(json={"batch_id": "fixture-batch", "researches": [research]})
        elif path == f"{standard}/fixture-batch/researches/fixture-request/pdf":
            pdf_attempts.append(path)
            if len(pdf_attempts) == 1:
                await route.fulfill(status=503, headers={"Retry-After": "5"},
                                    json={"detail": "Relatório ocupado."})
            else:
                await route.fulfill(content_type="application/pdf", body=b"%PDF-1.4")
        elif path == f"{standard}/fixture-batch/researches/fixture-request":
            await route.fulfill(json={"keyword": "Pesquisa sintética", "grid_size": 3, "total": 9,
                                     "points": [{"row": i//3, "col": i%3, "status": "ok", "rank": i+1}
                                                for i in range(9)]})
        else:
            await route.abort()

    async with async_playwright() as engine:
        async with await engine.chromium.launch() as browser:
            page = await browser.new_page(viewport={"width": 390, "height": 844})
            await page.route("**/*", serve)
            await page.goto("https://fixture.test/")
            await page.get_by_role("button", name="Pesquisa Comercial 3×3").click()
            frame = page.frame_locator("#commercial-research-frame")
            await frame.locator("#operator-id").fill("fixture")
            await frame.locator("#operator-token").fill("x" * 32)
            await frame.get_by_role("button", name="Entrar").click()
            await frame.locator("#standard-companies option[value='1']").wait_for(state="attached")
            await frame.locator("#standard-companies").select_option("1")
            await frame.locator("#standard-keywords").fill("Pesquisa sintética")
            await frame.get_by_role("button", name="Calcular estimativa").click()
            await frame.get_by_text("1 pesquisa · 9 consultas · estimativa US$ 0,0090.").wait_for()
            assert not attempts
            await frame.locator("#standard-confirm").evaluate("(button) => { button.click(); button.click(); }")
            await frame.locator("#standard-status").get_by_text("Envio sem confirmação. Tente recuperar com a mesma chave.").wait_for()
            assert len(attempts) == 1

            await page.reload()
            await page.get_by_role("button", name="Pesquisa Comercial 3×3").click()
            await frame.get_by_text("Envio sem confirmação.", exact=False).wait_for()
            await frame.locator("#standard-confirm").click()
            await frame.get_by_role("button", name="Ver grade").click()
            await frame.locator(".standard-heatmap > span").last.wait_for()
            assert await frame.locator(".standard-heatmap > span").count() == 9
            pdf = frame.get_by_role("link", name="PDF", exact=True)
            assert (await pdf.get_attribute("href")).endswith("/researches/fixture-request/pdf")
            await pdf.evaluate("(link) => { link.click(); link.click(); }")
            await frame.get_by_text("Relatório ocupado. Aguarde 5 segundos.").wait_for()
            assert len(pdf_attempts) == 1
            assert await frame.locator(".standard-heatmap > span").count() == 9
            async with page.expect_download() as download:
                await pdf.click()
            assert (await download.value).suggested_filename == "smart-grid-zuri.pdf"
            assert len(attempts) == 2 and len(batches) == 1

            expired = True
            await frame.locator("#standard-keywords").fill("Nova pesquisa sintética")
            await frame.get_by_role("button", name="Calcular estimativa").click()
            await frame.get_by_role("heading", name="Acesso de operador").wait_for()
            assert len(attempts) == 2
            await page.get_by_role("button", name="Voltar ao mapa").click()
            assert await page.locator("#commercial-research-dialog").is_hidden()
