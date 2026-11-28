import asyncio

from fastapi.testclient import TestClient

from app import db, main, prospecting
from app.grid import make_grid
from app.scan import run_scan


def test_live_capture_reprocess_dedup_top20_and_permissions(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "prospecting.db")
    monkeypatch.setenv("GEOGRID_COMMERCE_OPERATOR_TOKEN", "t" * 40)
    monkeypatch.setenv("GEOGRID_COMMERCE_OPERATOR_IDS", "operator.test")
    monkeypatch.delenv("ZURI_PROSPECTING_DATA_USE_APPROVED", raising=False)
    monkeypatch.delenv("ZURI_GOOGLE_COORDINATE_STORAGE_APPROVED", raising=False)
    with TestClient(main.app, base_url="https://testserver") as client:
        business = db.upsert_business({
            "name": "Alvo", "cid": "900", "place_id": "Target",
            "lat": -23.5, "lng": -46.6,
        })
        scan_id = db.create_scan(business, "padaria", 3, 1, -23.5, -46.6)
        db.set_scan_result_provider(scan_id, "dataforseo_live", live_depth=100)
        assert client.post(f"/api/commercial/admin/prospects/reprocess/{scan_id}").status_code == 401
        assert client.post("/api/commercial/admin/login", json={
            "operator_id": "operator.test", "operator_token": "t" * 40,
        }).status_code == 200
        settings = "/api/commercial/admin/prospects/live-depth"
        assert client.get(settings).json()["depth"] == 20
        assert client.put(settings, json={"depth": 101}).status_code == 422
        assert client.put(settings, json={"depth": 100}).json()["operator_id"] == "operator.test"
        assert client.get(settings).json()["depth"] == 100

        monkeypatch.setenv("ZURI_PROSPECTING_DATA_USE_APPROVED", "true")
        points = make_grid(-23.5, -46.6, 3, 1)
        candidate = {
            "name": "Concorrente", "place_id": "Place1", "phone": "+55 11 91234-5678",
            "url": "https://example.invalid", "position": 22, "lat": -23.5, "lng": -46.6,
        }

        async def mock_provider(point, _keyword):
            filler = [{"name": f"Resultado sem ID {i}"} for i in range(20)]
            target = {"name": "Alvo", "cid": 900, "place_id": "Target"}
            alias = {**candidate, "cid": "901"} if point != points[0] else candidate
            return filler + [target, alias]

        asyncio.run(run_scan(scan_id, None, concurrency=1, paid_fetch=mock_provider))
        scan = db.get_scan(scan_id)
        assert scan["live_depth"] == 100
        assert all(len(p["results"]) == 20 and p["rank"] is None for p in scan["points"])
        assert scan["metrics"]["found_pct"] == 0
        path = f"/api/commercial/admin/prospects/reprocess/{scan_id}"
        monkeypatch.setenv("ZURI_PROSPECTING_DATA_USE_APPROVED", "false")
        assert client.post(path).status_code == 403
        assert prospecting.exportable_prospects() == []
        monkeypatch.setenv("ZURI_PROSPECTING_DATA_USE_APPROVED", "true")
        first = client.post(path).json()
        assert first["captured"] == 9
        assert first["unique_candidates"] == 1
        assert client.post(path).json()["captured"] == 0
        listed = client.get("/api/commercial/admin/prospects", params={
            "provider": "dataforseo_live", "scan_id": scan_id, "contact": "mobile",
        }).json()
        assert listed["summary"]["live_raw_records"] == 9
        assert listed["summary"]["mobile"] == 1
        item, = listed["items"]
        assert item["cid"] == "901" and item["place_id"] == "Place1"
        assert item["lat"] is None and item["lng"] is None
        assert item["keyword"] == "padaria" and item["captured_at"]
        with db.connect() as connection:
            assert connection.execute("""
                SELECT count(*) FROM commercial_prospect_observations
                WHERE lead_id IS NULL AND diagnostic_id IS NULL AND result_rank = 22
            """).fetchone()[0] == 9
        assert len(prospecting.exportable_prospects()) == 1
