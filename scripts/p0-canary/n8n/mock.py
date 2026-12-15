import os
from http.server import ThreadingHTTPServer
from urllib.parse import urlparse
from uuid import UUID
import mock_services as m

scans = {}
points = {}
completed = set()
scenario = os.environ.get("SCENARIO")
if scenario == "extended":
    os.environ["MOCK_STANDARD_DEPTH"] = "100"

if scenario == "commercial":
    standard_response = m._json_response

    def with_simulated_cost(handler, status, value, extra_headers=None):
        if handler.path == "/v3/serp/google/maps/task_post" and value.get("tasks"):
            for task in value["tasks"]:
                task["cost"] = 0.0006
            value["cost"] = 0.0054
        return standard_response(handler, status, value, extra_headers)

    m._json_response = with_simulated_cost

class Handler(m.MockHandler):
    def do_GET(self):
        if self.path == "/state":
            m._json_response(self, 200, dict(points=len(points), extended=sum(p.get("contract_version")==2 and len(p["results"])==20 and len(p["prospecting_results"])==80 for p in points.values()), complete=bool(completed), completed_scans=len(completed), counts=m._counts))
        else:
            super().do_GET()

    def _task_post(self, body):
        lost = scenario == "lost" or (
            scenario == "commercial" and isinstance(body, list)
            and body and body[0].get("keyword") == "fixture-lost"
        )
        if lost:
            assert isinstance(body,list) and len(body)==9
            m._counts["task_post"] += 1
            self.close_connection=True
        else:
            super()._task_post(body)

    def do_POST(self):
        path = urlparse(self.path).path
        if path == "/api/external/scans":
            body = m._read_json(self)
            assert body["manual_claim_token"]
            request_id = str(UUID(body["external_request_id"]))
            if scenario == "commercial":
                assert body["external_business_id"] in {"manual-1", "manual-2"}
                scan_id = request_id
            else:
                assert body["external_business_id"] == "manual-1"
                assert request_id == os.environ["REQUEST_ID"]
                scan_id = "synthetic-scan"
            scan = dict(scan_id=scan_id, business_id=body["external_business_id"].removeprefix("manual-"),
                        grid_size=3, spacing_km=1, total=9, language_code="pt", keyword=body["keyword"],
                        center=dict(lat=0, lng=0),
                        points=[dict(row=i//3, col=i%3, lat=i/100, lng=i/100) for i in range(9)])
            assert scans.setdefault(scan_id, scan) == scan
            m._json_response(self, 200, scan)
        elif path.startswith("/api/external/scans/"):
            _, scan_id, action = path.rsplit("/", 2)
            assert scan_id in scans
            if action == "points":
                for point in m._read_json(self)["points"]:
                    key = scan_id, point["row"], point["col"]
                    assert points.setdefault(key, point) == point
            elif action == "complete":
                m._read_json(self)
                assert sum(key[0] == scan_id for key in points) == 9
                completed.add(scan_id)
            else:
                raise AssertionError("Unexpected FastAPI callback")
            m._json_response(self, 200, {"ok": True})
        else:
            super().do_POST()

ThreadingHTTPServer(("0.0.0.0", 8081), Handler).serve_forever()
