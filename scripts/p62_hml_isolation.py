#!/usr/bin/env python3
"""Prepare inactive HML workflows and verify an approved isolated Swarm stack."""

import argparse
import base64
import configparser
import copy
import json
import re
import subprocess
import sys
from pathlib import Path

NETWORK = "zuri-hml-p62"
DATABASE = "geogrid_homologacao"
CANDIDATE = "asterix_voip_geogrid-postgres"
PROXY = "zuri-hml-pg"
CALLBACK = "http://asterix_voip_geogrid-pdf-hml:8000"
MOCK = "http://zuri-hml-provider-mock:8081"
SHARED = {"rumw9iop1icqzo80k686u9oyo", "ox61kxx2pnc7g75o45wtd617t", "0o5tpc7rkzf6jrog1g6l4hqv2"}
DB_NETWORK = "rumw9iop1icqzo80k686u9oyo"
VOLUME = "geogrid-pdf-hml-data"
SERVICES = {
    "zuri-hml-fastapi": VOLUME, "zuri-hml-reconciler": VOLUME,
    "zuri-hml-n8n": "geogrid-n8n-hml-data", "zuri-hml-provider-mock": None, PROXY: None,
}
ROLES = {"worker": "zuri_hml_n8n", "reconciler": "zuri_hml_reconciler"}
GATES = {
    "GEOGRID_DB": "/data/geogrid-hml.sqlite",
    "ZURI_COMMERCIAL_DIAGNOSTICS_ENABLED": "false",
    "ZURI_N8N_EXPRESS_PIPELINE_ENABLED": "false",
    "GEOGRID_EXPRESS_BASIC_PDF_ENABLED": "false",
    "ZURI_COMMERCIAL_SIMULATOR_ENABLED": "false",
    "ZURI_N8N_LEADS_WEBHOOK_URL": "http://zuri-hml-n8n:5678/webhook/zuri-smart-grid-hml/leads",
    "ZURI_N8N_STATUS_WEBHOOK_URL": "http://zuri-hml-n8n:5678/webhook/zuri-smart-grid-hml/status",
}
FIXED_HTTP = {"/api/external/businesses", "/api/external/scans"}
DYNAMIC_HTTP = {
    "/api/external/scans/": (
        r"encodeURIComponent\(\$json\.scan_id\) \+ '/(?:points|complete)'",
        r"encodeURIComponent\(\$\('Classify and Normalize DataForSEO Result'\)\.item\.json\.scan_id\) \+ '/complete'",
    ),
    "/v1/places/": (r"encodeURIComponent\(\$json\.place_id\)",),
    "/v3/serp/google/maps/task_get/advanced/": (r"encodeURIComponent\(\$json\.task_id\)",),
}


def check(condition, label):
    if not condition:
        raise ValueError(label)


def load(path):
    return json.loads(path.read_text())


def source_files(root):
    files = sorted((root / "workflows/n8n").glob("0[1-4]-*.json"))
    check([p.name[:2] for p in files] == ["01", "02", "03", "04"], "four versioned workflows")
    return files


def validate_url(url):
    if url in {*(CALLBACK + path for path in FIXED_HTTP), MOCK + "/v3/serp/google/maps/task_post"}:
        return
    for path, expressions in DYNAMIC_HTTP.items():
        host = CALLBACK if path.startswith("/api/external/") else MOCK
        for expression in expressions:
            prefix = re.escape("={{ '" + host + path + "' + ")
            if re.fullmatch(prefix + expression + r" \}\}", url):
                return
    raise ValueError("HTTP URL outside the fixed HML contract")


def prepare(source):
    workflow = load(source)
    number = source.name[:2]
    for key in ("versionId", "triggerCount", "shared", "tags", "pinData", "meta"):
        workflow.pop(key, None)
    workflow.update(id="ZuriHmlP62Flow" + number, name="ZURI HML | P6.2 | " + number, active=False)
    for node in workflow["nodes"]:
        node.pop("credentials", None)
        parameters = node["parameters"]
        if node["type"] == "n8n-nodes-base.webhook":
            endpoint = {"01": "leads", "04": "status"}[number]
            check(parameters["path"] == "zuri-smart-grid/" + endpoint, "known source webhook")
            parameters["path"] = "zuri-smart-grid-hml/" + endpoint
            node["webhookId"] = "zuri-smart-grid-hml-" + endpoint
        if node["type"] == "n8n-nodes-base.httpRequest":
            parameters["url"] = (
                parameters["url"].replace("http://smart-grid:8000", CALLBACK)
                .replace("https://api.dataforseo.com", MOCK)
                .replace("https://places.googleapis.com", MOCK)
            )
            validate_url(parameters["url"])
            parameters.setdefault("options", {})["redirect"] = {"redirect": {"followRedirects": False}}
    return workflow


def verify(root, directory, bindings=None):
    for original in source_files(root):
        expected = prepare(original)
        actual = load(directory / original.name)
        check(actual["active"] is False and actual["id"] == expected["id"]
              and actual["name"] == expected["name"], "inactive HML workflow identity")
        check(actual["connections"] == expected["connections"], "versioned connections")
        nodes = copy.deepcopy(actual["nodes"])
        by_id = {node["id"]: node for node in load(original)["nodes"]}
        for node in nodes:
            credentials = node.pop("credentials", {})
            if bindings is None:
                check(not credentials, "templates contain no credential bindings")
                continue
            required = {}
            for kind in by_id[node["id"]].get("credentials", {}):
                url = node["parameters"].get("url", "")
                purpose = ("postgres" if kind == "postgres" else "dataforseo" if kind == "httpBasicAuth"
                           else "google" if MOCK in url else "callback")
                required[kind] = bindings[purpose]
            check({key: value["id"] for key, value in credentials.items()} == required,
                  "workflow uses only approved HML credential IDs")
        check(nodes == expected["nodes"], "versioned nodes, expressions and redirect policy")
    if bindings is not None:
        check(set(bindings) == {"postgres", "google", "dataforseo", "callback"}
              and len(set(bindings.values())) == 4 and all(bindings.values()), "distinct HML credential IDs")


def docker(kind, name):
    result = subprocess.run(["docker", kind, "inspect", name], capture_output=True, check=True)
    return json.loads(result.stdout)[0]


def service_policy():
    network = docker("network", NETWORK)
    check(network["Driver"] == "overlay" and network["Internal"] and not network["Attachable"],
          "private internal non-attachable HML overlay")
    check(network["Id"] not in SHARED, "new overlay distinct from production")
    services = subprocess.run(
        ["docker", "service", "ls", "--format", "{{.Name}}"], capture_output=True, check=True, text=True,
    ).stdout.splitlines()
    for service in set(services) - SERVICES.keys():
        membership = subprocess.run(
            ["docker", "service", "inspect", "--format", "{{json .Spec.TaskTemplate.Networks}}", service],
            capture_output=True, check=True, text=True,
        ).stdout
        check(network["Id"] not in {member["Target"] for member in json.loads(membership) or []},
              "no unexpected services on the HML overlay")
    for name, volume in SERVICES.items():
        spec = docker("service", name)["Spec"]
        task = spec["TaskTemplate"]
        container = task["ContainerSpec"]
        target_ids = {entry["Target"] for entry in task["Networks"]}
        expected = {network["Id"], DB_NETWORK} if name == PROXY else {network["Id"]}
        check(target_ids == expected, f"{name}: only approved network memberships")
        check(not spec.get("EndpointSpec", {}).get("Ports"), f"{name}: no published ports")
        check(not container.get("Hosts") and not container.get("DNSConfig")
              and not container.get("CapabilityAdd") and not container.get("Privileged", False),
              f"{name}: no extra hosts or extra capabilities")
        check(not any(x.get("Type") == "bind" for x in container.get("Mounts", [])),
              f"{name}: no host bind mounts")
        mounts = {(m.get("Source"), m.get("Target")) for m in container.get("Mounts", [])}
        destination = "/home/node/.n8n" if name == "zuri-hml-n8n" else "/data"
        check(mounts == ({(volume, destination)} if volume else set()), f"{name}: HML volume only")
        env = dict(entry.split("=", 1) for entry in container.get("Env", []))
        check(not any(re.search(
            r"(?:^|_)(?:KEY|TOKEN|PASSWORD|PASS|SECRET|DSN|PROXY)(?:$|_)|DATABASE_URL", key, re.I
        ) for key in env), f"{name}: sensitive configuration from HML secret files")
        check(all(x["SecretName"].startswith("zuri_hml_") for x in container.get("Secrets", [])),
              f"{name}: HML secret names only")
        if name in ("zuri-hml-reconciler", "zuri-hml-fastapi"):
            check("node.labels.zuri_hml_data==true" in task.get("Placement", {}).get("Constraints", []),
                  f"{name}: pinned SQLite node")
        if name == "zuri-hml-fastapi":
            check(all(env.get(k) == v for k, v in GATES.items()), "FastAPI ingress and renderer gates closed")
            check(any(CALLBACK.split("//")[1].split(":")[0] in x.get("Aliases", [])
                      for x in task["Networks"]), "FastAPI HML-only callback alias")
        if name == "zuri-hml-provider-mock":
            check(any("places.googleapis.com" in x.get("Aliases", [])
                      for x in task["Networks"]), "Google host alias resolves to the local simulator")
        if name == PROXY:
            configs = container.get("Configs", [])
            check(len(configs) == 1 and configs[0].get("File", {}).get("Name") == "/etc/pgbouncer/pgbouncer.ini",
                  "proxy uses only its mounted PgBouncer config")
            check(container.get("Args") == ["pgbouncer", "/etc/pgbouncer/pgbouncer.ini"],
                  "proxy command uses the inspected config")
            config = docker("config", configs[0]["ConfigID"])
            validate_proxy(base64.b64decode(config["Spec"]["Data"]).decode())


        containers = subprocess.run(
            ["docker", "ps", "--filter", f"label=com.docker.swarm.service.name={name}",
             "--format", "{{.ID}}"], capture_output=True, check=True, text=True,
        ).stdout.splitlines()
        check(len(containers) == 1, f"{name}: one local HML task to verify")
        if name == PROXY:
            for setting in ("/proc/sys/net/ipv4/ip_forward", "/proc/sys/net/ipv6/conf/all/forwarding"):
                value = subprocess.run(
                    ["docker", "exec", containers[0], "cat", setting], capture_output=True, check=True, text=True,
                ).stdout.strip()
                check(value == "0", "proxy is not an IPv4 or IPv6 router")
        else:
            for table in ("/proc/net/route", "/proc/net/ipv6_route"):
                routes = subprocess.run(
                    ["docker", "exec", containers[0], "cat", table], capture_output=True, check=True, text=True,
                ).stdout.splitlines()
                if table.endswith("/route"):
                    default_routes = any(row.split()[1] == "00000000" for row in routes[1:] if row.split())
                else:
                    default_routes = any(
                        fields[0] == "0" * 32 and fields[1] == "00" and fields[-1] != "lo"
                        for row in routes if (fields := row.split())
                    )
                check(not default_routes, f"{name}: no default egress route ({table})")


def database_policy():
    def sql(identity, command, database=DATABASE):
        return subprocess.run(
            ["psql", "-XAt", "-v", "ON_ERROR_STOP=1", "-c", command,
             f"service=zuri_hml_{identity} host={PROXY} port=6432 dbname={database} connect_timeout=3"],
            capture_output=True, text=True, timeout=10,
        )

    for identity, role in ROLES.items():
        result = sql(identity, "SELECT current_database(), current_user")
        check(result.returncode == 0 and result.stdout.strip() == f"{DATABASE}|{role}",
              f"{identity}: real HML database and principal")
        denied = sql(identity, "SELECT 1", "geogrid_queue")
        check(denied.returncode != 0 and "no such database: geogrid_queue" in denied.stderr.lower(),
              f"{identity}: PgBouncer rejected production database before backend")
        result = sql(identity, """
            SELECT to_regclass('public.geogrid_live_request_discards') IS NOT NULL
              AND to_regclass('public.geogrid_live_depth_tariffs') IS NOT NULL
              AND EXISTS (SELECT 1 FROM pg_attribute
                WHERE attrelid='public.geogrid_live_scans'::regclass
                  AND attname='depth' AND attnum>0 AND NOT attisdropped)
              AND to_regprocedure('public.geogrid_express_financially_settled(uuid)') IS NOT NULL
              AND to_regprocedure('public.geogrid_cancel_unclaimed_express(uuid,text)') IS NOT NULL
              AND to_regprocedure('public.geogrid_express_settled_batch(uuid[],text[])') IS NOT NULL,
              NOT has_function_privilege(current_user,
                'public.geogrid_cancel_unclaimed_express(uuid,text)','EXECUTE'),
              has_function_privilege(current_user,
                'public.geogrid_express_settled_batch(uuid[],text[])','EXECUTE'),
              has_table_privilege(current_user,'public.geogrid_requests','SELECT'),
              has_table_privilege(current_user,'public.geogrid_budget','UPDATE'),
              NOT (SELECT rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls
                   FROM pg_roles WHERE rolname=current_user)
        """)
        rights = "t|t|t|f|f|t" if identity == "reconciler" else "t|t|f|t|t|t"
        check(result.returncode == 0 and result.stdout.strip() == rights,
              f"{identity}: 012–014 and least-privilege checks")


def validate_proxy(text):
    config = configparser.ConfigParser(interpolation=None)
    config.read_string(text)
    check(set(config.sections()) == {"databases", "pgbouncer"} and not config.defaults(),
          "proxy config sections are closed")
    check(dict(config["databases"]) == {
        DATABASE: f"host={CANDIDATE} port=5432 dbname={DATABASE}",
    }, "PgBouncer contains one HML database mapping and no wildcard")
    check(dict(config["pgbouncer"]) == {
        "listen_addr": "*", "listen_port": "6432", "auth_type": "scram-sha-256",
        "auth_file": "/run/secrets/zuri_hml_pg_users", "pool_mode": "session", "max_client_conn": "32",
    }, "PgBouncer authentication and pool policy")


def webgl_policy(root, assets):
    import asyncio
    import os
    from unittest.mock import patch

    check(assets is not None, "pinned MapLibre fixtures required")
    sys.path[:0] = [str(root.resolve()), str(root.resolve() / "tests/integration")]
    from app import server_reports
    from app.grid import make_grid
    from test_p62_express import offline_pdf_assets

    sample = {
        "business_name": "HML WebGL fixture", "keyword": "fixture", "status": "done",
        "finished": "2026-01-01", "spacing_km": 1.0, "grid_size": 3, "total": 9,
        "result_provider": "simulator",
        "points": [{"lat": point.lat, "lng": point.lng, "rank": 1, "status": "ok"}
                   for point in make_grid(-23.5, -46.6, 3, 1)],
    }
    try:
        with patch.dict(os.environ, {
            "GEOGRID_MAP_PROVIDER": "openfreemap", "GEOGRID_MAP_STYLE": "liberty",
            "GEOGRID_MAP_STYLE_URL": "", "GEOGRID_MAP_PROVIDER_COMMERCIAL_USE_APPROVED": "true",
        }), offline_pdf_assets(assets):
            pdf = asyncio.run(server_reports.basic_pdf([sample]))
    except Exception as error:
        raise ValueError("official Basic renderer or offline WebGL failed") from error
    check(pdf.body.startswith(b"%PDF-") and pdf.body.count(b"/Type /Page\n") == 1,
          "Basic PDF one page with actual WebGL")



def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("prepare", "verify", "swarm", "database", "webgl"))
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--directory", type=Path)
    parser.add_argument("--bindings", type=Path)
    parser.add_argument("--map-assets", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "swarm":
            service_policy()
        elif args.action == "database":
            database_policy()
        elif args.action == "webgl":
            webgl_policy(args.root, args.map_assets)
        else:
            check(args.directory is not None, "workflow directory required")
            if args.action == "prepare":
                args.directory.mkdir(mode=0o750, parents=True, exist_ok=False)
                for source in source_files(args.root):
                    (args.directory / source.name).write_text(json.dumps(prepare(source), indent=2) + "\n")
            verify(args.root, args.directory, load(args.bindings) if args.bindings else None)
    except ValueError as error:
        # Report only fixed check names. JSON/parser exceptions may echo input.
        print("FAIL:", str(error) if type(error) is ValueError else "invalid configuration", file=sys.stderr)
        return 1
    except (OSError, KeyError, TypeError, subprocess.SubprocessError, configparser.Error):
        print("FAIL: unable to verify the required configuration", file=sys.stderr)
        return 1
    print("PASS:", args.action)
    return 0


if __name__ == "__main__":
    sys.exit(main())
