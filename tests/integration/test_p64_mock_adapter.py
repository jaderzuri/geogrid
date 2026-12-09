"""Exercise the existing outbox adapter's simulated HTTP contract only."""

from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
from threading import Thread

import httpx

import mock_services


def test_mock_adapter_replays_once_and_rejects_conflicts(tmp_path, monkeypatch):
    token = "isolated-adapter-test"
    monkeypatch.setenv("MOCK_CRM_TOKEN", token)
    monkeypatch.setattr(mock_services, "_crm_db", str(tmp_path / "crm.sqlite"))
    monkeypatch.setattr(mock_services, "_counts", {**mock_services._counts, "crm_events": 0})
    with ThreadingHTTPServer(("127.0.0.1", 0), mock_services.MockHandler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        url = f"http://127.0.0.1:{server.server_port}/internal/events"
        key = "synthetic-request:pdf_available:v1"
        headers = {"Authorization": f"Bearer {token}", "X-Idempotency-Key": key}
        payload = {"event_key": key, "event": {
            "source": "smart-grid", "diagnostic": {"request_id": "synthetic-request"},
            "report": {"state": "ready", "kind": "basic"},
        }}
        try:
            with ThreadPoolExecutor(2) as pool:
                results = list(pool.map(lambda _: httpx.post(url, headers=headers, json=payload), range(2)))
            assert [result.status_code for result in results] == [200, 200]
            assert results[0].json()["contact_id"] == results[1].json()["contact_id"]
            altered = {**payload, "event": {"report": {"state": "failed"}}}
            assert httpx.post(url, headers=headers, json=altered).status_code == 409
            assert httpx.post(url, json=payload).status_code == 401
        finally:
            server.shutdown()
            thread.join()
