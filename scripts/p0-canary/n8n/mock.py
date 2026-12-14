import os
from http.server import ThreadingHTTPServer
from urllib.parse import urlparse
import mock_services as m

points = {}
scan = None
completed = False

class Handler(m.MockHandler):
    def do_GET(self):
        if self.path == "/state":
            m._json_response(self, 200, dict(points=len(points), complete=completed, counts=m._counts))
        else:
            super().do_GET()

    def _task_post(self, body):
        if os.environ.get("SCENARIO") == "lost":
            assert isinstance(body,list) and len(body)==9
            m._counts["task_post"] += 1
            self.close_connection=True
        else:
            super()._task_post(body)

    def do_POST(self):
        global scan, completed
        path = urlparse(self.path).path
        if path == "/api/external/scans":
            body = m._read_json(self)
            assert body["external_business_id"] == "manual-1"
            assert body["manual_claim_token"]
            assert body["external_request_id"] == os.environ["REQUEST_ID"]
            scan = dict(scan_id="synthetic-scan", business_id="1", grid_size=3,
                        spacing_km=1, total=9, language_code="pt", keyword=body["keyword"],
                        center=dict(lat=0, lng=0),
                        points=[dict(row=i//3, col=i%3, lat=i/100, lng=i/100) for i in range(9)])
            m._json_response(self, 200, scan)
        elif path == "/api/external/scans/synthetic-scan/points":
            for point in m._read_json(self)["points"]:
                key = point["row"], point["col"]
                assert key not in points or points[key] == point
                points[key] = point
            m._json_response(self, 200, {"ok": True})
        elif path == "/api/external/scans/synthetic-scan/complete":
            m._read_json(self)
            assert len(points)==9
            completed=True
            m._json_response(self, 200, {"ok": True})
        else:
            super().do_POST()

ThreadingHTTPServer(("0.0.0.0", 8081), Handler).serve_forever()
