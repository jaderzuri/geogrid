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
VOLUME = "asterix_voip_geogrid-pdf-hml_geogrid-pdf-hml-data"
SERVICES = {
    "zuri-hml-fastapi": VOLUME, "zuri-hml-reconciler": VOLUME,
    "zuri-hml-n8n": "geogrid-n8n-hml-data", "zuri-hml-provider-mock": None, PROXY: None,
}
ROLES = {"worker": "zuri_hml_n8n", "reconciler": "zuri_hml_reconciler"}
GATES = {
    "GEOGRID_DB": "/data/geogrid.db",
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


def check_service_layout(name, task, network_id, volume):
    expected = {network_id, DB_NETWORK} if name == PROXY else {network_id}
    check({entry["Target"] for entry in task["Networks"]} == expected,
          f"{name}: only approved network memberships")
    mounts = task["ContainerSpec"].get("Mounts", [])
    destination = "/home/node/.n8n" if name == "zuri-hml-n8n" else "/data"
    expected_mounts = {(volume, destination, "volume")} if volume else set()
    check({(m.get("Source"), m.get("Target"), m.get("Type")) for m in mounts} == expected_mounts,
          f"{name}: HML volume only")
    check(task.get("Resources", {}).get("Limits", {}).get("MemoryBytes", 0) > 0,
          f"{name}: measured explicit memory limit required")


def check_reconciler(task, env):
    check(env.get("GEOGRID_DB") == GATES["GEOGRID_DB"], "reconciler uses HML SQLite")
    container = task["ContainerSpec"]
    check(container.get("Args") == ["python", "-m", "app.express_reconciler"],
          "reconciler command is restricted")
    check(any(item["SecretName"] == "zuri_hml_reconciler_dsn"
              and item.get("File", {}).get("Name") == "zuri_hml_reconciler_dsn"
              for item in container.get("Secrets", [])), "reconciler requires its own DSN secret")


def service_policy():
    nodes = subprocess.run(
        ["docker", "node", "ls", "--format", "{{.Hostname}}|{{.Status}}|{{.Availability}}|{{.ManagerStatus}}"],
        capture_output=True, check=True, text=True,
    ).stdout.splitlines()
    check(nodes == ["cportal-agenciazuri|Ready|Active|Leader"], "expected single-node ZURI Swarm")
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
    app_images = set()
    for name, volume in SERVICES.items():
        spec = docker("service", name)["Spec"]
        task = spec["TaskTemplate"]
        container = task["ContainerSpec"]
        check_service_layout(name, task, network["Id"], volume)
        check(spec.get("Mode", {}).get("Replicated", {}).get("Replicas") == 1,
              f"{name}: one HML replica")
        check(not spec.get("EndpointSpec", {}).get("Ports"), f"{name}: no published ports")
        check(not container.get("Hosts") and not container.get("DNSConfig")
              and not container.get("CapabilityAdd") and not container.get("Privileged", False),
              f"{name}: no extra hosts or extra capabilities")
        env = dict(entry.split("=", 1) for entry in container.get("Env", []))
        check(not any(re.search(
            r"(?:^|_)(?:KEY|TOKEN|PASSWORD|PASS|SECRET|DSN|PROXY)(?:$|_)|DATABASE_URL", key, re.I
        ) for key in env), f"{name}: sensitive configuration from HML secret files")
        check(all(x["SecretName"].startswith("zuri_hml_") for x in container.get("Secrets", [])),
              f"{name}: HML secret names only")
        if name in ("zuri-hml-reconciler", "zuri-hml-fastapi"):
            digest = container["Image"].rpartition("@")[2]
            check(re.fullmatch(r"sha256:[a-f0-9]{64}", digest), "FastAPI image must be pinned by digest")
            app_images.add(digest)
            check("node.labels.zuri_hml_data==true" in task.get("Placement", {}).get("Constraints", []),
                  f"{name}: pinned SQLite node")
        protected_aliases = {CALLBACK.split("//")[1].split(":")[0]: "zuri-hml-fastapi",
                             "places.googleapis.com": "zuri-hml-provider-mock", PROXY: PROXY}
        check(all(protected_aliases.get(alias, name) == name for attachment in task["Networks"]
                  for alias in attachment.get("Aliases", [])), f"{name}: HML DNS aliases not shared")
        if name == "zuri-hml-reconciler":
            check_reconciler(task, env)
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
        if name == "zuri-hml-reconciler":
            probe = """
from psycopg.conninfo import conninfo_to_dict
try:
    environment = dict(item.split(b"=", 1) for item in open("/proc/1/environ", "rb").read().split(b"\\0") if b"=" in item)
    config = conninfo_to_dict(environment[b"GEOGRID_EXPRESS_RECONCILER_DATABASE_URL"].decode())
    expected = {"host": "zuri-hml-pg", "port": "6432", "dbname": "geogrid_homologacao", "user": "zuri_hml_reconciler"}
    valid = all(config.get(key) == value for key, value in expected.items())
    valid &= not (set(config) - set(expected) - {"password", "sslmode", "sslrootcert"})
except Exception:
    valid = False
raise SystemExit(0 if valid else 1)
"""
            process = subprocess.run(
                ["docker", "exec", containers[0], "python", "-c", probe],
                capture_output=True, timeout=10,
            )
            check(process.returncode == 0, "reconciler process uses only the HML proxy and its restricted login")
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

    check(len(app_images) == 1, "FastAPI and reconciler reuse the same approved image digest")
    holders = subprocess.run(
        ["docker", "ps", "--filter", f"volume={VOLUME}", "--format",
         '{{.Label "com.docker.swarm.service.name"}}'],
        capture_output=True, check=True, text=True,
    ).stdout.splitlines()
    check(sorted(holders) == ["zuri-hml-fastapi", "zuri-hml-reconciler"],
          "only the approved FastAPI and reconciler may hold the existing SQLite volume")


def check_database_result(result, expected, label):
    check(result.returncode == 0 and result.stdout.strip() == expected, label)


def check_proxy_denial(result):
    message = result.stderr.lower()
    check(result.returncode != 0 and re.search(r'\bfatal:\s+no such database: geogrid_queue(?:\s|$)', message)
          and not re.search(r'password|authentication|timeout|refused|unreachable', message),
          "PgBouncer must reject production by database name")


def database_policy(activation_limit=None, campaign=None):
    # Fix the connection destination and ignore inherited alternate addresses.
    import os
    environment = {k: v for k, v in os.environ.items() if k not in {"PGHOSTADDR", "PGOPTIONS", "PGDATABASE"}}

    def sql(identity, command, database=DATABASE):
        return subprocess.run(
            ["psql", "-XAt", "-v", "ON_ERROR_STOP=1", "-c", command,
             f"service=zuri_hml_{identity} host={PROXY} port=6432 dbname={database} hostaddr= connect_timeout=3 options=-cdefault_transaction_read_only=on"],
            capture_output=True, text=True, timeout=10, env=environment,
        )

    for identity, role in ROLES.items():
        result = sql(identity, "SELECT current_database(), current_user")
        check_database_result(result, f"{DATABASE}|{role}", f"{identity}: real HML database and principal")
        check_proxy_denial(sql(identity, "SELECT 1", "geogrid_queue"))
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
                   FROM pg_roles WHERE rolname=current_user),
              NOT has_schema_privilege(current_user,'public','CREATE'),
              NOT EXISTS (SELECT 1 FROM pg_auth_members m WHERE m.member = current_user::regrole),
              NOT EXISTS (
                SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
                WHERE n.nspname='public'
                  AND p.proname IN ('geogrid_reconcile_post_cost','geogrid_reconcile_legacy_reservation',
                    'geogrid_claim_crm_outbox','geogrid_mark_crm_outbox_delivered',
                    'geogrid_mark_crm_outbox_failure','geogrid_revoke_status_token')
                  AND has_function_privilege(current_user,p.oid,'EXECUTE')
              ),
              NOT EXISTS (
                SELECT 1 FROM pg_proc p
                CROSS JOIN LATERAL aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) a
                WHERE p.oid=to_regprocedure('public.geogrid_express_settled_batch(uuid[],text[])')
                  AND a.privilege_type='EXECUTE'
                  AND a.grantee NOT IN (p.proowner,'zuri_hml_reconciler'::regrole)
              ),
              NOT EXISTS (
                SELECT 1 FROM pg_roles r JOIN pg_proc p
                  ON p.oid=to_regprocedure('public.geogrid_express_settled_batch(uuid[],text[])')
                WHERE r.rolcanlogin AND NOT r.rolsuper
                  AND r.oid NOT IN (p.proowner,'zuri_hml_reconciler'::regrole)
                  AND has_database_privilege(r.oid,current_database(),'CONNECT')
                  AND has_function_privilege(r.oid,p.oid,'EXECUTE')
              )
        """)
        rights = "t|t|t|f|f|t" if identity == "reconciler" else "t|t|f|t|t|t"
        check_database_result(result, rights + "|t|t|t|t|t", f"{identity}: 012–014 and least-privilege checks")
    if activation_limit is not None:
        check_activation(sql, activation_limit, campaign)


def check_activation(sql, limit, campaign):
    check(re.fullmatch(r"0\.\d{1,6}", limit) and float(limit) > 0 and
          re.fullmatch(r"[a-z0-9_-]{1,80}", campaign or ""), "explicit synthetic budget and campaign required")
    result = sql("worker", f"""
      SELECT EXISTS (
        SELECT 1 FROM public.geogrid_budget s
        JOIN public.geogrid_budget e ON e.scope_type='event' AND e.scope_key='{campaign}'
        WHERE s.scope_type='system' AND s.scope_key='default'
          AND s.enabled AND e.enabled AND NOT s.manual_standard_enabled
          AND s.max_pending_tasks=9 AND s.new_diagnostics_per_minute=1
          AND s.estimated_task_cost_usd > 0
          AND 9 * s.estimated_task_cost_usd <= LEAST(s.daily_cap_usd,e.cap_amount_usd)
          AND s.daily_cap_usd <= {limit} AND e.cap_amount_usd <= {limit}
          AND EXISTS (SELECT 1 FROM public.geogrid_retry_policy WHERE policy_key='processor')
          AND NOT EXISTS (SELECT 1 FROM public.geogrid_requests)
      )
    """)
    check_database_result(result, "t", "activation refused: synthetic financial controls or empty queue unverified")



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
    parser.add_argument("--activation-limit")
    parser.add_argument("--campaign")
    args = parser.parse_args()
    if bool(args.activation_limit) != bool(args.campaign):
        parser.error("--activation-limit and --campaign must be provided together")
    try:
        if args.action == "swarm":
            service_policy()
        elif args.action == "database":
            database_policy(args.activation_limit, args.campaign)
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
