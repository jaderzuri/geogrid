#!/usr/bin/env python3
"""Read-only HML capacity and Docker retention review. Never reclaims space."""

import argparse
import json
import os
import shutil
import subprocess
from collections import defaultdict
from pathlib import Path

MEMORY = ("hml_peak", "production_growth", "os_headroom")
DISK = (
    "image_increment", "pull_scratch", "backup", "restore", "sqlite_pdf",
    "logs", "rollback_increment", "production_growth",
)


RETAIN_PENDING = {
    "easypanel/asterix_voip/geogrid-pdf-hml:latest",
    "easypanel/asterix_voip/geogrid:latest",
    "zuri/geogrid:pre-go-p512b2-20261208",
    "smart-grid-rollback:20261128-113930",
    "easypanel/asterix_voip/geogrid:rollback-1e589d9",
}


def backing_mount(path, mounts):
    matches = [mount for mount in mounts if path == mount["Destination"]
               or path.startswith(mount["Destination"].rstrip("/") + "/")]
    return max(matches, key=lambda mount: len(mount["Destination"]), default=None)


def storage_inventory():
    targets = {"postgres": "asterix_voip_geogrid-postgres", "sqlite_prod": "asterix_voip_geogrid",
               "sqlite_hml": "asterix_voip_geogrid-pdf-hml", "sqlite_novo": "zuri-hml-fastapi"}
    for role, service in targets.items():
        ids = docker("ps", "-q", "--filter", f"label=com.docker.swarm.service.name={service}")
        for mounts, env in inspect("container", ids, '[{{json .Mounts}},{{json .Config.Env}}]'):
            key = "PGDATA" if role == "postgres" else "GEOGRID_DB"
            paths = [value for item in env if (pair := item.partition("="))[0] == key for value in [pair[2]]]
            path = paths[0] if len(paths) == 1 and paths[0].startswith("/") else ""
            mount = backing_mount(path, mounts) if path else None
            print(json.dumps({"serviço": service, "configuração": key, "path": path or None,
                              "mount": {k: mount.get(k) for k in ("Type", "Name", "Source", "Destination")}
                              if mount else None,
                              "classe": "CONFERIR_COM_ENGINE" if mount else "PERSISTENCIA_NAO_COMPROVADA"}))


def docker(*args):
    result = subprocess.run(["docker", *args], capture_output=True, text=True, check=True, timeout=30)
    return result.stdout.splitlines()


def inspect(kind, ids, fields):
    return [json.loads(row) for row in docker(kind, "inspect", "--format", fields, *ids)] if ids else []


def inventory(protected):
    containers = docker("ps", "-aq")
    attached = inspect("container", containers, '[{{json .Image}},{{json .Mounts}}]')
    container_images = {image for image, _ in attached}
    mounted = {m["Name"] for _, mounts in attached for m in mounts or [] if m["Type"] == "volume"}
    services = docker("service", "ls", "-q")
    current, history = set(), set()
    service_volumes = set()
    for service in services:
        rows = inspect("service", [service], '[{{json .Spec.TaskTemplate.ContainerSpec}},{{json .PreviousSpec}}]')
        spec, previous = rows[0]
        current.add(spec["Image"])
        service_volumes.update(m["Source"] for m in spec.get("Mounts", []) if m["Type"] == "volume")
        if previous and previous.get("TaskTemplate", {}).get("ContainerSpec"):
            old = previous["TaskTemplate"]["ContainerSpec"]
            history.add(old["Image"])
            service_volumes.update(m["Source"] for m in old.get("Mounts", []) if m["Type"] == "volume")
        history.update(docker("service", "ps", "--no-trunc", "--format", "{{.Image}}", service))

    images = inspect("image", sorted(set(docker("image", "ls", "-aq"))),
                     '[{{json .Id}},{{json .RepoTags}},{{json .RepoDigests}},{{json .Size}}]')
    for image, tags, digests, size in images:
        aliases = {image, *(tags or []), *(digests or [])}
        # Swarm may report name:tag@digest while image inspect reports name@digest.
        refs = aliases | {ref.rsplit("@", 1)[-1] for ref in digests or []}
        def matches(values):
            return any(ref in refs or ("@" in ref and ref.rsplit("@", 1)[-1] in refs) for ref in values)
        state = ("RETER_ATUAL" if matches(current) else "RETER_ROLLBACK" if matches(history | protected | RETAIN_PENDING)
                 else "RETER_CONTAINER" if image in container_images else "REVISAR_REFERENCIAS")
        print(json.dumps({"imagem": image, "tags": tags, "bytes_brutos": size, "classe": state},
                         ensure_ascii=False))
    for volume in docker("volume", "ls", "-q"):
        state = ("RETER_ASSOCIADO" if volume in mounted | service_volumes
                 else "REVISAR_FINALIDADE_SEM_REMOVER")
        print(json.dumps({"volume": volume, "classe": state}))


def evaluate(plan, mem, filesystem):
    findings = []
    evidence = plan.get("evidence")
    if not isinstance(evidence, str) or not evidence.strip() or plan.get("persistence_verified") is not True:
        findings.append(("WARNING", "faltam medições, evidência ou confirmação da persistência"))
    memory = plan.get("memory_bytes", {})
    if any(type(memory.get(key)) is not int or memory[key] <= 0 for key in MEMORY):
        findings.append(("WARNING", "orçamento de RAM incompleto"))
    elif sum(memory[key] for key in MEMORY) > mem:
        findings.append(("FAIL", "RAM disponível abaixo do pico mais margens; swap não é capacidade"))
    else:
        findings.append(("PASS", "RAM disponível cobre pico e margens declarados"))

    usage = defaultdict(int)
    available = {}
    disk = plan.get("disk", {})
    for name in DISK:
        item = disk.get(name, {})
        size, path = item.get("bytes"), item.get("path")
        if (type(size) is not int or size < 0 or (not size and name not in ("image_increment", "rollback_increment"))
                or not isinstance(path, str) or not Path(path).is_absolute()):
            findings.append(("WARNING", f"estimativa incompleta: {name}"))
            continue
        device, free = filesystem(path)
        usage[device] += size
        available[device] = min(free, available.get(device, free))
    for device, size in usage.items():
        free = available[device]
        findings.append(("PASS" if size <= free else "FAIL",
                         f"filesystem {device}: demanda {size} bytes, livres {free} bytes"))
    return findings


def filesystem(path):
    return os.stat(path).st_dev, shutil.disk_usage(path).free


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--retain-images", type=Path, help="one approved rollback image reference per line")
    args = parser.parse_args()
    try:
        keys = {"MemTotal", "MemAvailable", "SwapTotal", "SwapFree"}
        mem = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            key, _, rest = line.partition(":")
            if key in keys:
                mem[key] = int(rest.split()[0]) * 1024
        mem["SwapUsed"] = mem["SwapTotal"] - mem["SwapFree"]
        docker_root, = docker("info", "--format", "{{.DockerRootDir}}")
        print(json.dumps({"memoria_bytes": mem, "raiz_livre": shutil.disk_usage("/").free,
                          "docker_livre": shutil.disk_usage(docker_root).free}, ensure_ascii=False))
        print("\n".join(docker("system", "df")))
        for line in docker("system", "df", "-v"):
            if line.startswith("Containers space usage:"):
                break
            print(line)  # image section only; container commands may contain secrets
        print("\n".join(docker("stats", "--no-stream", "--format", "{{.Name}}\t{{.MemUsage}}")))
        protected = set(args.retain_images.read_text().splitlines()) if args.retain_images else set()
        inventory(protected)
        storage_inventory()
        plan = json.loads(args.plan.read_text()) if args.plan else {}
        findings = evaluate(plan, mem["MemAvailable"], filesystem)
    except (OSError, KeyError, TypeError, AttributeError, ValueError, subprocess.SubprocessError):
        print("FAIL: não foi possível coletar inventário ou validar o plano")
        return 2
    for status, message in findings:
        print(f"{status}: {message}")
    outcome = 2 if any(status == "FAIL" for status, _ in findings) else (
        1 if any(status == "WARNING" for status, _ in findings) else 0
    )
    print(f"{('PASS', 'WARNING', 'FAIL')[outcome]}: capacidade HML")
    return outcome


if __name__ == "__main__":
    raise SystemExit(main())
