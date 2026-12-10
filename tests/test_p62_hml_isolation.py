"""Local checks for HML workflow generation and fail-closed URL validation."""

import importlib.util
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("hml_isolation", ROOT / "scripts/p62_hml_isolation.py")
HML = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(HML)


def test_hml_templates_reject_dynamic_url_drift(tmp_path):
    for original in HML.source_files(ROOT):
        (tmp_path / original.name).write_text(json.dumps(HML.prepare(original)))
    HML.verify(ROOT, tmp_path)
    path = next(tmp_path.glob("03-*"))
    workflow = HML.load(path)
    node = next(node for node in workflow["nodes"] if node["type"] == "n8n-nodes-base.httpRequest")
    node["parameters"]["url"] = "={{ $json.destination }}"
    path.write_text(json.dumps(workflow))
    with pytest.raises(ValueError, match="versioned nodes"):
        HML.verify(ROOT, tmp_path)


def test_hml_proxy_rejects_wildcard():
    config = """[databases]
geogrid_homologacao = host=asterix_voip_geogrid-postgres port=5432 dbname=geogrid_homologacao
[pgbouncer]
listen_addr = *
listen_port = 6432
auth_type = scram-sha-256
auth_file = /run/secrets/zuri_hml_pg_users
pool_mode = session
max_client_conn = 32
"""
    HML.validate_proxy(config)
    with pytest.raises(ValueError, match="one HML database"):
        HML.validate_proxy(config.replace("[pgbouncer]", "* = host=unexpected\n[pgbouncer]"))
