"""Run explicitly inside the disposable P6.2 compose project (not pytest)."""
import hashlib
import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import httpx
import psycopg
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import business_finder, commercial_store, db, express_reconciler, landing, main


def create_lead(client, places_id, email):
    search = {
        "request_id": str(uuid.uuid4()), "business_name": "ZURI Homologação",
        "city": "São Paulo", "state": "SP",
    }
    secret = business_finder._signing_secret()
    nonce = uuid.uuid4().hex
    expires = int(time.time()) + 600
    db.create_business_finder_confirmation(hashlib.sha256(nonce.encode()).hexdigest(), expires)
    confirmation = business_finder._token({
        "purpose": "business_finder", "provider_id": "google_places", "reference_id": places_id,
        "stage": "confirmed", "nonce": nonce, "expires_at": expires, "search_request_id": search["request_id"],
        "query_hash": business_finder._query_hash(
            business_finder._query_from_input(business_finder.BusinessSearchIn(**search)), secret
        ),
    }, secret)
    token = uuid.uuid4().hex * 2
    response = client.post("/api/commercial/leads", json={
        "request_id": str(uuid.uuid4()), "status_token": token, "business_confirmed": True,
        "confirmation_token": confirmation, "search_request_id": search["request_id"],
        "business_search": search, "business_name": search["business_name"], "city": search["city"],
        "state": search["state"], "contact_name": "Contato Sintético", "email": email,
        "whatsapp": f"+5511999{int(uuid.uuid4().hex[:8], 16) % 10**6:06}",
        "campaign_id": "homolog-event", "privacy_acknowledged": True, "marketing_consent": False,
    })
    assert response.status_code == 201, response.text
    return {
        "request_id": str(uuid.uuid4()), "lead_id": response.json()["lead_id"], "status_token": token,
        "product_id": "express", "confirmed": True, "confirmation_token": confirmation,
        "search": search, "keyword": "marketing digital",
    }


def status(client, request):
    lead_id = request["lead_id"]
    response = client.post(f"/api/commercial/leads/{lead_id}/status", json={
        "lead_id": lead_id, "status_token": request["status_token"],
    })
    assert response.status_code == 200, response.text
    return response.json()["diagnostics"][0]


def run():
    assert os.environ["GEOGRID_DB"] == "/data/geogrid-homolog.sqlite"
    assert os.environ["ZURI_N8N_LEADS_WEBHOOK_URL"].startswith("http://n8n:5678/")
    with psycopg.connect(
        host="postgres", dbname="geogrid_queue", user="geogrid_homolog",
        password=os.environ["P62_TEST_POSTGRES_PASSWORD"], autocommit=True,
    ) as pg, TestClient(main.app) as client:
        submit = "/api/commercial/diagnostics"
        real_post = landing._post_to_n8n
        pg.execute("UPDATE geogrid_budget SET enabled = false WHERE scope_type = 'system'")

        async def lose_receipt(url, payload):
            await real_post(url, payload)
            raise HTTPException(503, "Synthetic response loss after durable enqueue")

        request = create_lead(client, "ChIJZuriHomolog", "success@example.test")
        unavailable = "http://n8n:1/webhook/zuri-smart-grid/leads"
        with patch.dict(os.environ, {"ZURI_N8N_LEADS_WEBHOOK_URL": unavailable}):
            response = client.post(submit, json=request)
            assert response.status_code == 503, response.text
        assert pg.execute(
            "SELECT count(*) FROM geogrid_requests WHERE request_id = %s", (request["request_id"],)
        ).fetchone() == (0,)
        with patch.object(landing, "_post_to_n8n", lose_receipt):
            response = client.post(submit, json=request)
            assert response.status_code == 503, response.text
        request_id = request["request_id"]
        assert commercial_store.get_diagnostic_by_request(request_id)["status"] == "reserved"
        assert pg.execute(
            "SELECT count(*) FROM geogrid_requests WHERE request_id = %s", (request_id,)
        ).fetchone() == (1,)
        with ThreadPoolExecutor(2) as pool:
            responses = list(pool.map(lambda _: client.post(submit, json=request), range(2)))
        for response in responses:
            assert response.status_code == 202 and response.json()["duplicate"], response.text

        cancelled = create_lead(client, "ChIJZuriBranchMock", "cancel@example.test")
        response = client.post(submit, json=cancelled)
        assert response.status_code == 202, response.text
        cancel_id = cancelled["request_id"]
        token_hash = hashlib.sha256(cancelled["status_token"].encode()).hexdigest()
        assert pg.execute("SELECT geogrid_cancel_unclaimed_express(%s, %s)", (cancel_id, "0" * 64)).fetchone() == ("not_confirmed",)
        for _ in range(2):
            assert pg.execute("SELECT geogrid_cancel_unclaimed_express(%s, %s)", (cancel_id, token_hash)).fetchone() == ("cancelled",)
        assert commercial_store.get_diagnostic_by_request(cancel_id)["queue_settled_at"] is None
        dsn = psycopg.conninfo.make_conninfo(
            host="postgres", dbname="geogrid_queue", user="geogrid_homolog",
            password=os.environ["P62_TEST_POSTGRES_PASSWORD"],
        )
        _, checked, settled = express_reconciler.reconcile_batch(dsn)
        assert (checked, settled) == (2, 1)
        assert status(client, cancelled)["status"] == "cancelled"
        assert commercial_store.get_diagnostic_by_request(cancel_id)["queue_settled_at"]
        pg.execute("UPDATE geogrid_budget SET enabled = true WHERE scope_type = 'system'")

        deadline = time.monotonic() + 100
        while time.monotonic() < deadline:
            current = status(client, request)
            if current["status"] == "done" and commercial_store.get_diagnostic_by_request(request_id)["queue_settled_at"]:
                break
            time.sleep(1)
        else:
            raise AssertionError((current, pg.execute(
                "SELECT status, error_category, budget_reservation_state, claim_token, finished_at "
                "FROM geogrid_requests WHERE request_id = %s", (request_id,)
            ).fetchone()))

        assert current["progress"] == current["total"] == 9
        row = pg.execute(
            "SELECT scan_id, status, task_post_authorization_count, budget_reserved_usd, actual_cost_known "
            "FROM geogrid_requests WHERE request_id = %s", (request_id,)
        ).fetchone()
        scan_id = str(row[0])
        assert row[1:] == ("done", 1, 0, True), row
        assert pg.execute(
            "SELECT count(*) FROM geogrid_tasks WHERE request_id = %s AND task_id IS NOT NULL", (request_id,)
        ).fetchone() == (9,)

        assert pg.execute("SELECT count(*) FROM geogrid_budget WHERE reserved_amount_usd <> 0").fetchone() == (0,)
        paid_hash = hashlib.sha256(request["status_token"].encode()).hexdigest()
        assert pg.execute("SELECT geogrid_cancel_unclaimed_express(%s, %s)", (request_id, paid_hash)).fetchone() == (
            "reconciliation_required",
        )
        # Simulate conflicting terminal status with accounting or work still held.
        with pg.transaction(force_rollback=True):
            pg.execute("UPDATE geogrid_requests SET status = 'failed', budget_reserved_usd = 0.01 "
                       "WHERE request_id = %s", (request_id,))
            assert pg.execute("SELECT geogrid_express_financially_settled(%s)", (request_id,)).fetchone() == (False,)
            pg.execute("UPDATE geogrid_requests SET budget_reserved_usd = 0 WHERE request_id = %s", (request_id,))
            pg.execute("UPDATE geogrid_tasks SET state = 'pending' WHERE request_id = %s AND point_index = 0", (request_id,))
            assert pg.execute("SELECT geogrid_express_financially_settled(%s)", (request_id,)).fetchone() == (False,)
        assert pg.execute("SELECT geogrid_express_financially_settled(%s)", (request_id,)).fetchone() == (True,)

        headers = {"Authorization": f"Bearer {os.environ['GEOGRID_EXTERNAL_API_TOKEN']}", "X-GeoGrid-Client-ID": "t2s-landing"}
        base = f"http://127.0.0.1:8000/api/external/scans/{scan_id}"
        for _ in range(2):
            callback = httpx.post(f"{base}/complete", headers=headers, json={})
            assert callback.status_code == 200 and callback.json()["idempotent"], callback.text

        metrics = httpx.get("http://mock-services:8081/__mock__/metrics").json()
        assert metrics["counts"]["task_post"] == 1 and metrics["counts"]["crm_events"] == 0, metrics
        print("P6.2 OK: receipt recovery, cancellation twice, nine tasks, one mock submission, zero held balance, duplicate callback")
        print(metrics)


if __name__ == "__main__":
    run()
