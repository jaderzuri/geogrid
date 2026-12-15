from app import db, main, prospecting, server_reports
from app.prospect_audit import summarize


def test_top20_is_invariant_when_the_target_is_at_position_46(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "isolated.db")
    monkeypatch.setenv("ZURI_PROSPECTING_DATA_USE_APPROVED", "true")
    db.init_db()
    business_id = db.upsert_business({"name": "Alvo", "cid": "46", "lat": -23.5, "lng": -46.6})
    candidates = [
        {"name": "Alvo" if rank == 46 else f"Concorrente {rank}", "cid": str(rank), "position": rank}
        for rank in range(1, 101)
    ]
    scans = []
    for depth in (20, 100):
        scan, _ = db.create_external_scan("t2s-landing", str(depth), "manual-target",
                                          "termo", "pt", registered_business_id=business_id)
        updates = []
        for index, point in enumerate(scan["points"]):
            update = {key: point[key] for key in ("row", "col", "lat", "lng")}
            update.update(task_id=f"task-{depth}-{index}", status="ok", results=candidates[:20])
            if depth == 100:
                extras = [dict(item) for item in candidates[20:]]
                extras[0]["place_id"] = "place-conflict-a" if index == 0 else "place-conflict-b"
                update["prospecting_results"] = extras
            updates.append(update)
        db.save_external_points("t2s-landing", scan["external_id"], updates)
        finished = db.complete_external_scan("t2s-landing", scan["external_id"], allow_partial=False,
                                             completion_reason=None, failure_reason=None)["scan"]
        scans.append(finished)
    a, b = scans
    assert a["metrics"] == b["metrics"]
    assert main.analyze_stored_scan(a) == main.analyze_stored_scan({**b, "id": a["id"]})
    assert [p["rank"] for p in a["points"]] == [p["rank"] for p in b["points"]] == [None] * 9
    assert server_reports._report_html([a]) == server_reports._report_html([b])
    preview = prospecting.capture_completed_scan(b["id"], operator_scope="operator.test", dry_run=True)
    assert preview["distinct_candidate_keys"] == 98
    assert preview["identity_conflicts"] == 1
    capture = prospecting.capture_completed_scan(b["id"], operator_scope="operator.test")
    assert (capture["unique_candidates"], capture["identity_conflicts"], capture["captured"]) == (98, 1, 882)
    assert prospecting.capture_completed_scan(b["id"], operator_scope="operator.test")["captured"] == 0
    assert summarize("operator.test")["scans"][0]["max_observed_depth"] == 100
    assert summarize("operator.other")["totals"]["companies"] == 0
