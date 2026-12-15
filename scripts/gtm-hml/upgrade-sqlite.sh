#!/usr/bin/env bash
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
root=$PWD
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
mkdir "$work/legacy"
git archive 75adaeb9f24729463790c8b07d25bec27098f86e app | tar -x -C "$work/legacy"
export GEOGRID_DB="$work/reference.db"
export PYTHON="${PYTHON:-python}"
(
  cd "$work/legacy"
  "$PYTHON" - <<'PY'
import os
import sqlite3
from app import db

db.init_db()
db.upsert_business({"name":"Histórico sintético", "lat": -23.5, "lng": -46.6})
with sqlite3.connect(os.environ["GEOGRID_DB"]) as source, sqlite3.connect("restored.db") as restore:
    source.backup(restore)
    assert restore.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    assert restore.execute("SELECT name FROM businesses").fetchone() == ("Histórico sintético",)
PY
)
echo 'PASS SQLite backup restored and integrity confirmed in separate file'
export GEOGRID_DB="$work/legacy/restored.db"
"$PYTHON" - <<'PY'
from app import db

db.init_db()
with db.connect() as conn:
    conn.execute("""
        INSERT INTO commercial_prospects(identity_hash,identity_type,source_provider,source_license,
           data_mode,storage_authorized,export_eligible,name,first_seen_at,last_seen_at,qualification,operator_scope)
        VALUES ('synthetic-rollback','cid','dataforseo_standard','fixture','authorized',1,1,'Candidato sintético',
                '2026-01-01','2026-01-01','standard','fixture-carreta')
    """)
PY
cp "$root/scripts/gtm-hml/rollback_guard.py" "$work/legacy/rollback_guard.py"
(
  cd "$work/legacy"
  "$PYTHON" - <<'PY'
from fastapi.testclient import TestClient
from app import db
from rollback_guard import app

db.init_db()
with TestClient(app) as client:
    assert client.get("/").status_code == 200
    for path in ("/api/commercial/admin", "/api/commercial/admin/prospects",
                 "/api/commercial/admin/export/prospects.csv", "/api/commercial/admin%2Fprospects"):
        assert client.get(path).status_code == 503, path
PY
)
"$PYTHON" - <<'PY'
from app import db, prospecting

db.init_db()
assert len(prospecting.list_prospects(operator_scope="fixture-carreta")) == 1
assert not prospecting.list_prospects(operator_scope="fixture-other")
with db.connect() as conn:
    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert conn.execute("SELECT name FROM businesses").fetchone()[0] == "Histórico sintético"
PY
echo 'PASS legacy backend under administrative guard and V2 restart with scoped data preserved'
