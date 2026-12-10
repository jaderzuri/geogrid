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


@pytest.mark.parametrize("url", [
    "https://api.dataforseo.com/v3/serp/google/maps/task_post",
    "https://gbp.zurismartech.com.br/api/external/scans",
    "={{ 'http://asterix_voip_geogrid-pdf-hml:8000/api/external/scans/' + $json.url }}",
])
def test_non_hml_urls_fail(url):
    with pytest.raises(ValueError, match="HTTP URL"):
        HML.validate_url(url)


def test_rejects_changed_redirect_and_wrong_credential(tmp_path):
    bindings = {name: f"hml-{name}" for name in ("postgres", "callback", "google", "dataforseo")}
    for source in HML.source_files(ROOT):
        workflow = HML.prepare(source)
        for original, node in zip(HML.load(source)["nodes"], workflow["nodes"]):
            for kind in original.get("credentials", {}):
                url = node["parameters"].get("url", "")
                identity = ("postgres" if kind == "postgres" else "dataforseo" if kind == "httpBasicAuth"
                            else "google" if HML.MOCK in url else "callback")
                node.setdefault("credentials", {})[kind] = {"id": bindings[identity]}
        (tmp_path / source.name).write_text(json.dumps(workflow))
    HML.verify(ROOT, tmp_path, bindings)
    path = next(tmp_path.glob("02-*"))
    workflow = HML.load(path)
    node = next(node for node in workflow["nodes"] if node["type"] == "n8n-nodes-base.httpRequest")
    credentials = node["credentials"]
    kind, = credentials
    original = credentials[kind]["id"]
    credentials[kind]["id"] = "production"
    path.write_text(json.dumps(workflow))
    with pytest.raises(ValueError, match="credential IDs"):
        HML.verify(ROOT, tmp_path, bindings)
    credentials[kind]["id"] = original
    node["parameters"]["options"]["redirect"]["redirect"]["followRedirects"] = True
    path.write_text(json.dumps(workflow))
    with pytest.raises(ValueError, match="redirect policy"):
        HML.verify(ROOT, tmp_path, bindings)


@pytest.mark.parametrize("stderr", [
    "connection timeout", "FATAL: password authentication failed", "connection refused",
    "FATAL: no such database: geogrid_queue\nconnection timeout",
])
def test_pg_denial_must_be_explicit(stderr):
    from subprocess import CompletedProcess

    with pytest.raises(ValueError, match="reject production"):
        HML.check_proxy_denial(CompletedProcess([], 2, "", stderr))
    HML.check_proxy_denial(CompletedProcess([], 2, "", 'psql: FATAL: no such database: geogrid_queue'))


def test_forbidden_database_rights_fail(monkeypatch):
    from subprocess import CompletedProcess

    def sql(args, **kwargs):
        query = args[args.index("-c") + 1]
        if "SELECT current_database(), current_user" in query:
            return CompletedProcess(args, 0, "geogrid_homologacao|zuri_hml_n8n\n", "")
        if query == "BEGIN READ ONLY; SELECT 1; ROLLBACK;":
            return CompletedProcess(args, 2, "", "FATAL: no such database: geogrid_queue")
        assert "aclexplode" in query and "pg_auth_members" in query
        return CompletedProcess(args, 0, "t|t|t|t|t|t|t|t|t|t|t\n", "")

    monkeypatch.setattr(HML.subprocess, "run", sql)
    with pytest.raises(ValueError, match="least-privilege"):
        HML.database_policy()


@pytest.mark.parametrize("network,volume,limit,error", [
    (HML.DB_NETWORK, HML.VOLUME, 1024, "memberships"),
    ("isolated", "production-data", 1024, "HML volume"),
    ("isolated", HML.VOLUME, 0, "memory limit"),
])
def test_layout_rejects_unsafe_service(network, volume, limit, error):
    task = {"Networks": [{"Target": network}],
            "ContainerSpec": {"Mounts": [{"Source": volume, "Target": "/data", "Type": "volume"}]},
            "Resources": {"Limits": {"MemoryBytes": limit}}}
    with pytest.raises(ValueError, match=error):
        HML.check_service_layout("zuri-hml-fastapi", task, "isolated", HML.VOLUME)


def test_reconciler_rejects_wrong_database_file():
    with pytest.raises(ValueError, match="HML SQLite"):
        HML.check_reconciler({}, {"GEOGRID_DB": "/data/production.sqlite"})


def test_activation_rejects_missing_financial_controls():
    from subprocess import CompletedProcess

    with pytest.raises(ValueError, match="activation refused"):
        HML.check_activation(lambda *_: CompletedProcess([], 0, "f\n", ""), "0.01", "synthetic")


def test_capacity_fails_when_disk_or_ram_do_not_cover_plan():
    spec = importlib.util.spec_from_file_location("hml_capacity", ROOT / "scripts/p62_hml_capacity.py")
    capacity = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(capacity)
    plan = {"evidence": "fixture", "persistence_verified": True,
            "memory_bytes": {key: 5 for key in capacity.MEMORY},
            "disk": {key: {"path": "/fixture", "bytes": 5} for key in capacity.DISK}}
    assert [status for status, _ in capacity.evaluate(plan, 14, lambda _: (1, 39))] == ["FAIL", "FAIL"]
    assert [status for status, _ in capacity.evaluate(plan, 15, lambda _: (1, 40))] == ["PASS", "PASS"]
    assert any(status == "WARNING" for status, _ in capacity.evaluate({}, 100, lambda _: (1, 100)))
    assert capacity.backing_mount("/data/pg/main", [{"Destination": "/data"}, {"Destination": "/data/pg"}]) == {
        "Destination": "/data/pg",
    }
