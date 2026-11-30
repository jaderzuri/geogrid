"""Exercise Leaflet and MapLibre together, with only the basemap source simulated."""

import os
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright

from app.grid import make_grid
from app.main import index


def test_layout_transitions_keep_the_liberty_adapter_and_full_grid(monkeypatch):
    directory = os.environ.get("GEOGRID_TEST_MAP_LAYOUT_ASSETS")
    if not directory:
        pytest.skip("requires the pinned Leaflet/MapLibre assets")
    assets = Path(directory)
    monkeypatch.setenv("GEOGRID_MAP_PROVIDER", "openfreemap")
    monkeypatch.setenv("GEOGRID_MAP_STYLE", "liberty")
    static = Path(__file__).resolve().parents[1] / "app" / "static"
    html = index().body
    coordinates = [[-52, -29], [-41, -29], [-41, -17], [-52, -17], [-52, -29]]
    style = {
        "version": 8,
        "sources": {"fixture": {"type": "geojson", "data": {
            "type": "Feature", "properties": {}, "geometry": {
                "type": "Polygon", "coordinates": [coordinates],
            },
        }}},
        "layers": [{"id": "cartografia", "type": "fill", "source": "fixture",
                    "paint": {"fill-color": "#cadccf"}}],
    }

    def make_scan(size):
        points = [{
            "row": p.row, "col": p.col, "lat": p.lat, "lng": p.lng, "rank": 1, "status": "ok",
            "results": [{"name": "Empresa teste", "cid": "101", "position": 1},
                        {"name": "Concorrente teste", "cid": "102", "position": 2}],
        } for p in make_grid(-23.5, -46.6, size, 1)]
        return {
            "id": size, "business_id": 1, "business_name": "Empresa teste", "business_cid": "101",
            "keyword": "fixture", "created": "2026-11-28", "finished": "2026-11-28",
            "status": "done", "center_lat": -23.5, "center_lng": -46.6,
            "grid_size": size, "spacing_km": 1, "progress": size * size, "total": size * size,
            "points": points, "metrics": {"arp": 1, "atrp": 1, "solv": 100, "found_pct": 100},
            "competitors": [{"name": "Concorrente teste", "cid": "102",
                             "found_pct": 100, "atrp": 2, "solv": 100}],
        }

    def handle(route):
        url = route.request.url
        path = url.split("?")[0]
        name = path.rsplit("/", 1)[-1]
        if url == "http://smart-grid.test/":
            route.fulfill(body=html, content_type="text/html")
        elif path.endswith("/styles/liberty"):
            route.fulfill(json=style, headers={"access-control-allow-origin": "*"})
        elif name in {"leaflet.js", "leaflet.css", "maplibre-gl.js", "maplibre-gl.css", "leaflet-maplibre-gl.js"}:
            route.fulfill(path=assets / name, headers={"access-control-allow-origin": "*"})
        elif "/static/" in path and name in {"style.css", "print.css", "app.js"}:
            route.fulfill(path=static / name)
        elif "/api/scans/" in path and name.isdigit():
            route.fulfill(json=make_scan(int(name)))
        elif name == "analysis":
            route.fulfill(json={"metrics": {}, "points": []})
        elif path.endswith("/api/businesses"):
            route.fulfill(json=[])
        else:
            route.abort()

    ready_layout = """() => {
        const frame = document.querySelector("#map");
        return mapReady && !resizing && map.getSize().equals(L.point(frame.clientWidth, frame.clientHeight));
    }"""

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(args=["--enable-unsafe-swiftshader"])
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.route("**/*", handle)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto("http://smart-grid.test/")
        page.evaluate("openScan(3)")
        page.wait_for_function(ready_layout)
        page.evaluate("window.initialVectorMap = vectorMap")
        expect(page.locator(".leaflet-control-attribution")).to_contain_text("OpenFreeMap")
        expect(page.locator(".leaflet-marker-pane .pin")).to_have_count(9)
        page.locator("#compTable tbody tr").click()
        page.evaluate("window.originalMetrics = JSON.stringify(S.scan.metrics)")
        mode = page.locator("#analysisMode")
        orientation = page.locator("#printOrientation")
        for i in range(10):
            mode.select_option("basic" if i % 2 else "advanced")
            page.wait_for_function(ready_layout)
            before = page.evaluate("[map.getCenter().lat, map.getCenter().lng, map.getZoom()]")
            orientation.select_option("landscape" if i % 2 else "portrait")
            assert page.evaluate("[map.getCenter().lat, map.getCenter().lng, map.getZoom()]") == before
            expect(page.locator(".leaflet-marker-pane .pin")).to_have_count(9)
        expect(page.locator("#pdfOrientationNote")).to_be_visible()
        for toggle in ("#scanToggle", "#compToggle", "#scanToggle", "#compToggle"):
            before = page.locator(toggle).get_attribute("aria-expanded")
            page.locator(toggle).press("Enter")
            expect(page.locator(toggle)).to_have_attribute("aria-expanded", "false" if before == "true" else "true")
            page.wait_for_function(ready_layout)
        assert page.evaluate("S.competitor.name") == "Concorrente teste"
        assert page.evaluate("JSON.stringify(S.scan.metrics)") == page.evaluate("window.originalMetrics")
        for size in (5, 7, 9, 3):
            page.set_viewport_size({"width": 1120 + size, "height": 820 + size})
            page.evaluate("(size) => openScan(size)", size)
            page.wait_for_function("mapReady && vectorMap === window.initialVectorMap")
            expect(page.locator(".leaflet-marker-pane .pin")).to_have_count(size ** 2)
            assert page.evaluate("""() => {
                const frame = document.querySelector('#map').getBoundingClientRect();
                return Array.from(document.querySelectorAll('.leaflet-marker-pane .pin')).every(pin => {
                    const box = pin.getBoundingClientRect();
                    return box.left >= frame.left && box.right <= frame.right &&
                           box.top >= frame.top && box.bottom <= frame.bottom;
                });
            }""")
        page.evaluate("vectorMap.fire('error', {error: new Error('falha simulada')})")
        expect(page.locator("#mapRetry")).to_be_visible()
        page.locator("#mapRetry").click()
        page.wait_for_function("mapReady && vectorMap === window.initialVectorMap")
        page.set_viewport_size({"width": 780, "height": 890})
        page.wait_for_function(ready_layout)
        expect(page.locator("#scanCard")).to_be_visible()
        expect(page.locator("#compCard")).to_be_visible()
        page.set_viewport_size({"width": 1280, "height": 900})
        page.wait_for_function(ready_layout)
        evidence = os.environ.get("GEOGRID_TEST_PDF_EVIDENCE")
        if evidence:
            page.screenshot(path=Path(evidence) / "mapa-interativo.png")
        for layout in ("portrait", "landscape"):
            orientation.select_option(layout)
            page.evaluate("window.printed = false; window.print = () => { window.printed = true; }")
            before = page.evaluate("[map.getCenter().lat, map.getCenter().lng, map.getZoom()]")
            page.locator("#printBtn").click()
            page.wait_for_function("window.printed === true")
            page.emulate_media(media="print")
            expect(page.locator("#printMap")).to_be_visible()
            expect(page.locator("#mapTileStatus")).to_be_hidden()
            assert page.evaluate("[map.getCenter().lat, map.getCenter().lng, map.getZoom()]") == before
            if evidence:
                page.pdf(path=Path(evidence) / f"manual-{layout}.pdf", prefer_css_page_size=True,
                         print_background=True, display_header_footer=False)
            page.emulate_media(media="screen")
            page.evaluate("window.dispatchEvent(new Event('afterprint'))")
            page.wait_for_function(ready_layout)
        assert errors == []
        browser.close()
