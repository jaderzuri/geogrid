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
        preview = client.post(path, params={"dry_run": True}).json()
        assert preview == {
            "dry_run": True, "captured": 0, "raw_candidates": 9,
            "distinct_candidate_keys": 2, "with_phone": 2, "identity_conflicts": 0,
        }
        assert prospecting.exportable_prospects() == []
        batch_path = "/api/commercial/admin/prospects/reprocess-page"
        assert client.post(batch_path, json={"dry_run": False}).status_code == 422
        page = client.post(batch_path, json={"business_id": business, "limit": 1}).json()
        assert page["items"] == [{"scan_id": scan_id, **preview}]
        assert page["through_id"] == scan_id and page["next_after_id"] is None
        empty_page = client.post(batch_path, json={"after_id": scan_id, "through_id": scan_id}).json()
        assert empty_page["items"] == []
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
        second_page = client.get("/api/commercial/admin/prospects", params={"offset": 1}).json()
        assert second_page["items"] == [] and second_page["summary"]["unique_companies"] == 1
        export = client.get("/api/commercial/admin/export/prospects.csv", params={"excel": True})
        assert export.content.startswith(b"\xef\xbb\xbfname;phone;")
        assert "'+55 11 91234-5678" in export.text

        monkeypatch.setenv("ZURI_PROSPECTING_DATA_USE_APPROVED", "false")
        revoked = client.get("/api/commercial/admin/prospects").json()
        assert revoked["items"] == []
        assert revoked["summary"]["unique_companies"] == revoked["summary"]["live_raw_records"] == 0
        assert client.get("/api/commercial/admin/export/prospects.csv").status_code == 403


def test_prospect_observations_and_positions_follow_scan_and_keyword_filters(tmp_path, monkeypatch):
    import json

    monkeypatch.setattr(db, "DB_PATH", tmp_path / "prospect-scopes.db")
    monkeypatch.setenv("ZURI_PROSPECTING_DATA_USE_APPROVED", "true")
    db.init_db()
    business = db.upsert_business({"name": "Alvo", "cid": "900", "lat": -23.5, "lng": -46.6})
    points = make_grid(-23.5, -46.6, 3, 1)
    scans = []
    for keyword, positions in (("padaria", [4]), ("café", [2, 7])):
        scan = db.create_scan(business, keyword, 3, 1, -23.5, -46.6)
        db.set_scan_result_provider(scan, "dataforseo_live", live_depth=20)
        for point, position in zip(points, positions):
            results = [{"name": "Outro resultado"}] * (position - 1)
            results.append({"name": "Concorrente", "cid": "901", "position": position})
            db.save_point(scan, point, None, "ok", results, None)
        db.finish_scan(scan, "done", None, None)
        prospecting.capture_completed_scan(scan)
        scans.append(scan)

    summary = {}
    item, = prospecting.list_prospects(scan_id=scans[0], summary=summary)
    assert item["scan_id"] == scans[0] and item["keyword"] == "padaria"
    assert item["observation_count"] == summary["observations"] == 1
    assert item["best_rank"] == 4
    assert item["record_status"] == "new"
    assert json.loads(item["provider_positions_by_point"]) == [
        {"point_row": 0, "point_col": 0, "position": 4},
    ]
    assert summary["live_raw_records"] == 3
    assert prospecting.list_prospects(scan_id=scans[0], keyword="café") == []
    other, = prospecting.list_prospects(keyword="CAFé")
    assert other["scan_id"] == scans[1] and other["observation_count"] == 2
    assert [point["position"] for point in json.loads(other["provider_positions_by_point"])] == [2, 7]
    global_item, = prospecting.list_prospects()
    assert global_item["observation_count"] == 3
    assert len(json.loads(global_item["provider_positions_by_point"])) == 3
