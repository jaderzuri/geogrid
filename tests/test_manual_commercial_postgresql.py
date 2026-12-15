import os
from decimal import Decimal
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psycopg
import pytest
from fastapi import Response
from fastapi.testclient import TestClient
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app import db, main, server_reports
from app.grid import make_grid
from psycopg import sql
from psycopg.conninfo import make_conninfo
from uuid import uuid5


def test_permanent_manual_commercial_policy(monkeypatch, tmp_path):
    dsn = os.environ.get("GEOGRID_TEST_LIVE_POSTGRES_DSN")
    depth = int(os.environ.get("GEOGRID_TEST_STANDARD_DEPTH", "20"))
    if not dsn:
        pytest.skip("requires disposable PostgreSQL migrated through 011")
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "manual.db")
    db.init_db()
    historical_business = db.upsert_business({"name": "Grupo Rps — fixture", "lat": -23.5, "lng": -46.6})
    historical = db.create_scan(historical_business, "pesquisa histórica sintética", 3, 1, -23.5, -46.6)
    for index, point in enumerate(make_grid(-23.5, -46.6, 3, 1), start=1):
        db.save_point(historical, point, index, "ok", [], None)
    db.finish_scan(historical, "done", {"arp": 5, "found_pct": 100}, [])
    historical_snapshot = db.get_scan(historical)
    assert historical_snapshot["business_name"] == "Grupo Rps — fixture"
    with psycopg.connect(dsn) as connection:
        installed = connection.execute("SELECT to_regclass('geogrid_manual_standard_batches')").fetchone()[0]
        if not installed:
            pytest.skip("requires migration 011")
        connection.execute("""
            UPDATE geogrid_budget SET enabled = true, manual_standard_enabled = false,
                estimated_task_cost_usd = .001, estimated_priority_task_cost_usd = .002,
                daily_cap_usd = .1, default_event_cap_usd = .05, max_pending_tasks = 9,
                new_diagnostics_per_minute = 100
            WHERE scope_type = 'system'
        """)
        batch = uuid4()
        request = uuid5(batch, "0")
        command = Path("scripts/p0-canary/install.sql").read_text().split("\n", 1)[1]
        for name, value in {"request_id": str(request), "batch_id": str(batch),
                            "business_id": str(historical_business + 1), "keyword": "palavra sintética"}.items():
            command = command.replace(f":'{name}'", sql.Literal(value).as_string(connection))
    with psycopg.connect(dsn, autocommit=True) as connection:
        connection.execute(command)
        connection.execute("UPDATE public.geogrid_budget SET manual_standard_enabled=false WHERE scope_type='system'")
        connection.execute(Path("scripts/manual-commercial/install.sql").read_text().split("\n", 1)[1])
        connection.execute(Path("scripts/p0-canary/install-worker.sql").read_text().split("\n", 1)[1])
        connection.execute("ALTER ROLE p0_worker LOGIN PASSWORD 'isolated-worker-fixture'")
        connection.execute("UPDATE public.geogrid_budget SET manual_standard_enabled=true WHERE scope_type='system'")
        connection.execute("UPDATE geogrid_retry_policy SET response_recovery_enabled=true WHERE policy_key='processor'")
        connection.execute("""
            CREATE ROLE fixture_fastapi LOGIN PASSWORD 'isolated-fastapi-fixture'
              NOSUPERUSER NOCREATEROLE NOCREATEDB NOREPLICATION NOBYPASSRLS;
            GRANT SELECT ON public.geogrid_budget, public.geogrid_standard_depth_tariffs,
                public.geogrid_manual_standard_batches, public.geogrid_requests,
                public.geogrid_tasks TO fixture_fastapi;
            GRANT INSERT ON public.geogrid_manual_standard_batches,
                public.geogrid_requests TO fixture_fastapi;
        """)
    app_dsn = make_conninfo(dsn, user="fixture_fastapi", password="isolated-fastapi-fixture")
    with psycopg.connect(app_dsn) as connection:
        assert connection.execute("""
            SELECT NOT rolsuper AND NOT rolcreaterole AND NOT rolbypassrls
            FROM pg_roles WHERE rolname=current_user
        """).fetchone() == (True,)
        assert connection.execute("""
            SELECT NOT has_table_privilege(current_user,'public.geogrid_budget','UPDATE')
               AND NOT has_table_privilege(current_user,'public.geogrid_standard_depth_tariffs','UPDATE')
        """).fetchone() == (True,)
    worker_dsn = make_conninfo(dsn, user="p0_worker", password="isolated-worker-fixture")
    assert db.get_scan(historical) == historical_snapshot
    for key, value in {
        "GEOGRID_FINANCE_DATABASE_URL": app_dsn,
        "GEOGRID_MANUAL_STANDARD_ENABLED": "true",
        "GEOGRID_STANDARD_DEPTH_100_ENABLED": "true",
        "ZURI_PROSPECTING_DATA_USE_APPROVED": "true",
        "GEOGRID_MANUAL_COMMERCIAL_ENABLED": "true",
        "ZURI_COMMERCIAL_DIAGNOSTICS_ENABLED": "true",
        "ZURI_DATAFORSEO_COMMERCIAL_USE_APPROVED": "true",
        "ZURI_GOOGLE_UPSTREAM_USE_APPROVED": "true",
        "GEOGRID_MAP_PROVIDER_COMMERCIAL_USE_APPROVED": "true",
        "GEOGRID_COMMERCE_OPERATOR_TOKEN": "t" * 40,
        "GEOGRID_COMMERCE_OPERATOR_IDS": "operator.test,operator.other",
        "GEOGRID_EXTERNAL_API_TOKEN": "isolated-standard-test",
    }.items():
        monkeypatch.setenv(key, value)
    path = "/api/commercial/admin/standard-scans"
    worker = {
        "Authorization": "Bearer isolated-standard-test",
        "X-GeoGrid-Client-ID": "t2s-landing",
    }
    with TestClient(main.app, base_url="https://testserver") as client:
        csv_rows = ["business_id,keywords,grid_size,spacing_km"]
        for i in range(1):
            business = db.upsert_business({"name": f"Empresa {i}", "lat": -23.5 + i / 100, "lng": -46.6})
            csv_rows.append(f"{business},palavra sintética,3,1")
        payload = {"csv_text": "\n".join(csv_rows)}
        csrf = {"X-GeoGrid-Manual": "1"}
        assert client.post(path + "/quote", json=payload, headers=csrf).status_code == 401
        assert client.post("/api/commercial/admin/login", json={
            "operator_id": "operator.test", "operator_token": "t" * 40,
        }).status_code == 200
        assert client.post(path + "/quote", json=payload).status_code == 403
        assert client.post(path + "/quote", json=payload, headers={**csrf, "Origin": "https://other.test"}).status_code == 403
        main_headers = {**csrf, "X-GeoGrid-Main": "1"}
        registration = {"name": "Empresa cadastrada no painel", "lat": -23.5, "lng": -46.6}
        monkeypatch.setenv("GEOGRID_MANUAL_COMMERCIAL_ENABLED", "false")
        assert client.post(path + "/businesses", headers=main_headers, json=registration).status_code == 503
        monkeypatch.setenv("GEOGRID_MANUAL_COMMERCIAL_ENABLED", "true")
        registered = client.post(path + "/businesses", headers=main_headers, json=registration)
        assert registered.status_code == 201
        assert db.get_business(registered.json()["id"])["name"] == registration["name"]

        main_payload = {"modality": "normal", "companies": [{
            "business_id": business, "keywords": ["palavra sintética"], "grid_size": 3,
        }]}
        assert client.post(path + "/quote", json=payload, headers=main_headers).status_code == 422
        assert client.post(path + "/quote", json={
            **main_payload, "modality": "priority",
        }, headers=main_headers).status_code == 422
        assert client.post(path + "/quote", json={
            "companies": [{**main_payload["companies"][0], "grid_size": 5}],
        }, headers=main_headers).status_code == 422
        extended = {**main_payload, "prospecting_depth": 100}
        assert not client.post(path + "/quote", json=extended, headers=main_headers).json()["enabled"]
        with psycopg.connect(dsn) as connection:
            connection.execute("INSERT INTO geogrid_standard_depth_tariffs VALUES (100,.001,false)")
        assert not client.post(path + "/quote", json=extended, headers=main_headers).json()["enabled"]
        with psycopg.connect(dsn) as connection:
            connection.execute("UPDATE geogrid_standard_depth_tariffs SET enabled=true")
        assert client.post(path + "/quote", json=extended, headers=main_headers).json()["enabled"]
        if depth == 100:
            main_payload = extended
        quote = client.post(path + "/quote", json=main_payload, headers=main_headers)
        assert quote.status_code == 200, quote.text
        assert quote.json()["queries"] == 9
        assert Decimal(quote.json()["total_usd"]) == Decimal(".009")
        plan, = quote.json()["research_plan"]
        assert plan["queries"] == 9 and plan["grid_size"] == 3
        assert Decimal(plan["estimated_usd"]) == Decimal(".009")
        planning_companies = []
        for index in range(10):
            company = db.upsert_business({"name": f"Planejamento {index}", "lat": -23.5 + index/100, "lng": -46.6})
            planning_companies.append({"business_id": company, "keywords": ["termo 1", "termo 2", "termo 3"], "grid_size": 3})
        plan_quote = client.post(path + "/quote", json={"companies": planning_companies}, headers=csrf).json()
        assert (plan_quote["researches"], plan_quote["queries"], Decimal(plan_quote["total_usd"])) == (30, 270, Decimal(".270"))
        assert not plan_quote["enabled"]
        with psycopg.connect(dsn) as connection:
            assert connection.execute("SELECT count(*) FROM geogrid_requests").fetchone()[0] == 0
        large = client.post(path + "/quote", headers=csrf, json={
            "companies": [{"business_id": business, "keywords": ["palavra sintética"], "grid_size": 5}],
        }).json()
        assert (large["enabled"], large["required_capacity"], large["max_pending_tasks"]) == (False, 25, 9)

        payload = main_payload
        headers = {**main_headers, "Idempotency-Key": str(batch)}
        with psycopg.connect(dsn) as connection:
            connection.execute("""
                INSERT INTO geogrid_budget(scope_type,scope_key,cap_amount_usd)
                VALUES ('daily',to_char(now() AT TIME ZONE 'UTC','YYYY-MM-DD'),0.008)
            """)
        blocked = client.post(path + "/quote", json=payload, headers=csrf).json()
        assert blocked["enabled"] is False and "diário" in blocked["blocked_reason"]
        assert client.post(path, json={**payload, "approved_total_usd": ".009"}, headers=headers).status_code == 409
        with psycopg.connect(dsn) as connection:
            connection.execute("UPDATE geogrid_budget SET cap_amount_usd=.1 WHERE scope_type='daily'")

        assert client.post(path, json={**payload, "approved_total_usd": ".008"}, headers=headers).status_code == 409

        def submit():
            return client.post(path, json={**payload, "approved_total_usd": ".009"}, headers=headers)

        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = [f.result() for f in [pool.submit(submit), pool.submit(submit)]]
        assert (first.status_code, second.status_code) == (202, 202)
        assert first.json() == second.json()
        assert client.post(path, json={**payload, "approved_total_usd": ".009"},
                           headers={**csrf, "Idempotency-Key": str(uuid4())}).status_code == 409
        with TestClient(main.app, base_url="https://testserver") as other:
            assert other.post("/api/commercial/admin/login", json={
                "operator_id": "operator.other", "operator_token": "t" * 40,
            }).status_code == 200
            assert other.get(path + f"/{batch}").status_code == 404
            assert other.get(path).json()["batches"] == []
            assert other.post(path, json={**payload, "approved_total_usd": ".009"}, headers=headers).status_code == 409

        with psycopg.connect(worker_dsn, row_factory=dict_row) as connection:
            task = connection.execute(
                "SELECT * FROM geogrid_claim_processor_request('claim')"
            ).fetchone()
            assert task["request_id"] == request and task["manual_batch_id"] == batch
            assert task["budget_reserved_usd"] == Decimal(".009")
        request_id, claim = task["request_id"], task["claim_token"]
        with psycopg.connect(dsn) as connection:
            with pytest.raises(psycopg.errors.InsufficientPrivilege), connection.transaction():
                connection.execute("UPDATE public.geogrid_requests SET keyword='fora da autorização' WHERE request_id=%s", (request_id,))
            with pytest.raises(psycopg.errors.InsufficientPrivilege), connection.transaction():
                connection.execute("UPDATE public.geogrid_manual_standard_batches SET operator_id='outro' WHERE batch_id=%s", (batch,))
        scan_body = {
            "external_request_id": str(request_id),
            "external_business_id": f"manual-{task['manual_business_id']}",
            "keyword": task["keyword"], "manual_claim_token": str(claim),
        }
        response = client.post("/api/external/scans", headers=worker, json=scan_body)
        assert response.status_code == 200, response.text
        scan = response.json()
        points = [{k: point[k] for k in ("row", "col", "lat", "lng")} for point in scan["points"]]
        assert len(points) == 9
        args = (request_id, claim, scan["scan_id"])
        with psycopg.connect(worker_dsn) as connection:
            assert connection.execute("""
                SELECT geogrid_prepare_tasks(%s,%s,%s,%s,%s,%s,%s)
            """, (*args, scan["business_id"], scan["center"]["lat"], scan["center"]["lng"], Jsonb(points))).fetchone()[0]
        for invalid in ({**scan_body, "manual_claim_token": str(uuid4())},
                        {**scan_body, "external_business_id": "manual-999"}):
            assert client.post("/api/external/scans", headers=worker, json=invalid).status_code == 403
        if depth == 100:
            with psycopg.connect(worker_dsn) as connection:
                with pytest.raises(psycopg.Error), connection.transaction():
                    connection.execute("SELECT geogrid_authorize_task_post(%s,%s,%s)", args)
            with psycopg.connect(dsn) as connection:
                with pytest.raises(psycopg.Error), connection.transaction():
                    connection.execute("UPDATE geogrid_requests SET standard_depth=20 WHERE request_id=%s", (request_id,))
                connection.execute("UPDATE geogrid_standard_depth_tariffs SET unit_cost_usd=.002")
            with psycopg.connect(worker_dsn) as connection:
                with pytest.raises(psycopg.Error), connection.transaction():
                    connection.execute("SELECT geogrid_authorize_standard_depth(%s,%s,%s)", args)
            with psycopg.connect(dsn) as connection:
                connection.execute("UPDATE geogrid_standard_depth_tariffs SET unit_cost_usd=.001")
        def authorize(args):
            try:
                with psycopg.connect(worker_dsn) as connection:
                    return connection.execute("SELECT geogrid_authorize_standard_depth(%s,%s,%s)", args).fetchone()[0]
            except psycopg.Error as exc:
                return str(exc).splitlines()[0]

        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(authorize, [args, args, (uuid4(), claim, scan["scan_id"])]))
        assert results[:2].count(depth) == 1
        assert isinstance(results[2], str)
        assert authorize(args) != depth

        # A lost response leaves only the paid authorization, no recoverable receipt.
        with psycopg.connect(worker_dsn) as connection:
            assert connection.execute("""
                SELECT geogrid_record_processor_error(
                    %s,%s,'Paid DataForSEO task_post - No Automatic Retry',
                    'SUBMISSION_UNCERTAIN','ECONNRESET','fixture-post',NULL
                )
            """, (request_id, claim)).fetchone()[0]
            assert not connection.execute("SELECT * FROM geogrid_claim_paid_response_recovery('no-receipt')").fetchall()
        assert authorize(args) != depth
        with psycopg.connect(dsn) as connection:
            assert connection.execute("""
                SELECT status,budget_reservation_state,budget_reserved_usd
                FROM geogrid_requests WHERE request_id=%s
            """, (request_id,)).fetchone() == ("submission_uncertain", "held_uncertain", Decimal(".009"))
            assert connection.execute("""
                SELECT count(*) FROM geogrid_tasks
                WHERE request_id=%s AND post_attempt_count=1 AND task_id IS NULL
            """, (request_id,)).fetchone()[0] == 9

        post = [{**point, "task_id": f"{request_id}-{i}", "cost": ".0006", "status_code": 20100}
                for i, point in enumerate(points)]
        with psycopg.connect(worker_dsn) as connection:
            assert connection.execute("SELECT geogrid_journal_paid_response(%s,%s,'fixture',%s)",
                                      (request_id, claim, Jsonb({"fixture": post}))).fetchone()[0]
        with psycopg.connect(worker_dsn) as connection:
            recovered = connection.execute("SELECT * FROM geogrid_claim_paid_response_recovery('after-restart')").fetchone()
            assert recovered[0] == request_id
            assert connection.execute("SELECT geogrid_save_post_response(%s,%s,%s,%s)",
                                      (request_id, claim, Jsonb(recovered[3]["fixture"]), Decimal(".0054"))).fetchone()[0] == "submitted"
            assert connection.execute("SELECT geogrid_mark_paid_response_recovered(%s,%s)",
                                      (request_id, recovered[5])).fetchone()[0]
        assert authorize(args) != depth
        # Poll using a new connection after persisting task IDs.
        with psycopg.connect(worker_dsn) as connection:
            polled = connection.execute("""
                SELECT task_id,row_index,col_index,claim_token,latitude,longitude
                FROM geogrid_claim_pending_tasks('poll-restart', 9)
            """).fetchall()
            assert len(polled) == 9
            for task_id, _, _, token, _, _ in polled:
                assert connection.execute("SELECT geogrid_poll_standard_depth(%s,%s)", (task_id, token)).fetchone()[0] == depth
        received = [{"row": row, "col": col, "lat": lat, "lng": lng, "status": "no_results", "dataforseo_task_id": task_id}
                    for task_id, row, col, _, lat, lng in polled]
        candidates = [{"name": f"Concorrente sintético {rank}", "cid": str(9400000 + rank),
                       "position": rank} for rank in range(1, depth + 1)]
        received[0].update(status="ok", results=candidates[:20])
        if depth == 100:
            received[0].update(contract_version=2, prospecting_results=candidates[20:])
        else:
            unauthorized = {**received[0], "contract_version": 2, "prospecting_results": []}
            assert client.post(f"/api/external/scans/{scan['scan_id']}/points",
                               headers=worker, json={"points": [unauthorized]}).status_code == 403
        res = client.post(f"/api/external/scans/{scan['scan_id']}/points", headers=worker, json={"points": received})
        assert res.status_code == 200, res.text
        assert client.post(f"/api/external/scans/{scan['scan_id']}/points", headers=worker,
                           json={"points": received}).json()["idempotent"] is True
        assert res.status_code == 200, res.text
        with psycopg.connect(worker_dsn) as connection:
            for task_id, row, col, token, _, _ in polled:
                assert connection.execute("""
                    SELECT geogrid_record_task_result(%s,%s::smallint,%s::smallint,%s,%s,
                        'no_results',20000,NULL,NULL,NULL,'[]')
                """, (request_id, row, col, task_id, token)).fetchone()[0]
            assert connection.execute("SELECT geogrid_ready_to_finalize(%s)", (request_id,)).fetchone()[0]
            res = client.post(f"/api/external/scans/{scan['scan_id']}/complete", headers=worker, json={})
            assert res.status_code == 200, res.text
            assert connection.execute("SELECT geogrid_finalize_request(%s)", (request_id,)).fetchone()[0] == "done"

        progress = client.get(f"{path}/{batch}").json()["researches"]
        assert len(progress) == 1
        assert all(r["status"] == "done" and r["completed_points"] == 9 for r in progress)
        research_path = path + f"/{batch}/researches/{request}"
        assert len(client.get(research_path).json()["points"]) == 9

        preview = client.post(path + "/recover", headers=csrf, json={"request_ids": [str(request)]}).json()
        assert preview["items"][0]["distinct_candidate_keys"] == depth
        recover = {"request_ids": [str(request)], "through_id": preview["through_id"], "dry_run": False}
        imported = client.post(path + "/recover", headers=csrf, json=recover).json()
        assert imported["items"][0]["captured"] == depth
        assert client.post(path + "/recover", headers=csrf, json=recover).json()["items"][0]["captured"] == 0
        export_path = "/api/commercial/admin/export/prospects.csv"
        candidate = client.get("/api/commercial/admin/prospects").json()["items"][0]
        history_path = f"/api/commercial/admin/prospects/{candidate['id']}/history"
        assert client.get(history_path).json()["summary"]["observations"] == 1
        assert client.get("/api/commercial/admin/prospects/audit").json()["totals"]["companies"] == depth
        selected = client.get(export_path, params={"selected_ids": candidate["id"], "excel": True})
        assert len(selected.text.splitlines()) == 2

        export = client.get(export_path, params={"q": "sintético 1", "excel": True})
        assert b"Concorrente sint" in export.content and b"Concorrente sint\xc3\xa9tico 2;" not in export.content
        async def offline_pdf(scans):
            assert len(scans[0]["points"]) == 9
            return Response(b"%PDF fixture", media_type="application/pdf")

        monkeypatch.setattr(server_reports, "basic_pdf", offline_pdf)
        assert client.get(research_path + "/pdf").headers["content-type"] == "application/pdf"
        with TestClient(main.app, base_url="https://testserver") as other:
            assert other.post("/api/commercial/admin/login", json={
                "operator_id": "operator.other", "operator_token": "t" * 40,
            }).status_code == 200
            assert other.get(research_path).status_code == 404
            assert other.get(research_path + "/pdf").status_code == 404
            assert other.post(path + "/recover", headers=csrf, json=recover).json()["items"] == []
            assert other.get("/api/commercial/admin/prospects").json()["items"] == []
            assert other.get(history_path).status_code == 404
            assert other.get("/api/commercial/admin/prospects/audit").json()["totals"]["companies"] == 0
            assert b"Concorrente" not in other.get(export_path, params={
                "excel": True, "selected_ids": candidate["id"],
            }).content


    with psycopg.connect(dsn) as connection:
        connection.execute("SELECT pg_advisory_xact_lock(1847219, 1)")
        connection.execute("UPDATE public.geogrid_standard_depth_tariffs SET enabled=false WHERE depth=100")
        journal = connection.execute("""
            SELECT to_jsonb(j) FROM geogrid_paid_response_journal j WHERE request_id=%s
        """, (request,)).fetchall()
        assert len(journal) == 1
    with psycopg.connect(dsn, autocommit=True) as connection:
        for path in ("scripts/p0-canary/disable.sql", "scripts/manual-commercial/rollback.sql"):
            connection.execute(Path(path).read_text().split("\n", 1)[1])
        assert connection.execute("""
            SELECT tgenabled FROM pg_trigger WHERE tgrelid='public.geogrid_requests'::regclass
            AND tgname='geogrid_p0_manual_canary_guard'
        """).fetchone() == ("O",)
        assert connection.execute("SELECT commercial_approval IS NOT NULL FROM geogrid_manual_standard_batches").fetchone() == (True,)
        assert connection.execute("""
            SELECT spent_amount_usd, reserved_amount_usd FROM geogrid_budget
            WHERE scope_type='event' AND scope_key='manual-standard'
        """).fetchone() == (Decimal(".0054"), Decimal("0"))

        assert connection.execute("""
            SELECT to_jsonb(j) FROM geogrid_paid_response_journal j WHERE request_id=%s
        """, (request,)).fetchall() == journal
        assert connection.execute("""
            SELECT standard_depth FROM geogrid_requests WHERE request_id=%s
        """, (request,)).fetchone() == (depth,)
    with db.connect() as connection:
        assert connection.execute("SELECT count(*) FROM commercial_prospect_observations").fetchone()[0] == depth
    assert db.get_scan(historical) == historical_snapshot
