"""Capture and export eligibility for businesses already present in completed scans."""

import hashlib
import json
import math
import os
import re
import unicodedata

from . import db
from .commercial import prospecting_storage_approved


_LICENSE_LABELS = {
    "simulator": "synthetic-only",
    "dataforseo_standard": "operator-approved-use",
    "dataforseo_live": "operator-approved-use",
}


def _normalized(value: str) -> str:
    decomposed = unicodedata.normalize("NFD", value)
    return "".join(
        character
        for character in decomposed
        if not unicodedata.combining(character)
    ).casefold().strip()


def _candidate_identity(provider: str, candidate: dict) -> tuple[str, str] | None:
    cid = candidate.get("cid")
    if provider == "dataforseo_live" and isinstance(cid, int) and not isinstance(cid, bool):
        cid = str(cid)
    if isinstance(cid, str) and cid.strip():
        kind, value = "cid", cid.strip().casefold()
    else:
        place_id = candidate.get("place_id")
        if isinstance(place_id, str) and place_id.strip():
            kind, value = "place_id", place_id.strip() if provider == "dataforseo_live" else place_id.strip().casefold()
        else:
            if provider == "dataforseo_live":
                return None
            name = candidate.get("name")
            if not isinstance(name, str) or not name.strip():
                return None
            address = candidate.get("address")
            if isinstance(address, str) and address.strip():
                kind = "name_address"
                value = f"{_normalized(name)}|{_normalized(address)}"
            else:
                lat, lng = candidate.get("lat"), candidate.get("lng")
                if (
                    not isinstance(lat, (int, float))
                    or isinstance(lat, bool)
                    or not isinstance(lng, (int, float))
                    or isinstance(lng, bool)
                    or not math.isfinite(lat)
                    or not math.isfinite(lng)
                ):
                    return None
                kind = "name_location"
                value = f"{_normalized(name)}|{lat:.3f}|{lng:.3f}"
    digest = hashlib.sha256(f"{provider}|{kind}|{value}".encode("utf-8")).hexdigest()
    return kind, digest


def _target_match(candidate: dict, point: dict, target: dict) -> bool:
    cid = candidate.get("cid")
    place_id = candidate.get("place_id")
    if cid and target.get("cid") and str(cid) == str(target["cid"]):
        return True
    if place_id and target.get("place_id") and place_id == target["place_id"]:
        return True
    if (
        point.get("rank") is not None
        and candidate.get("_result_rank") == point["rank"]
        and _normalized(str(candidate.get("name") or ""))
        == _normalized(str(target.get("name") or ""))
    ):
        return True
    return False


def _qualification(data_mode: str, observations: int, best_rank: int | None) -> str:
    if data_mode == "synthetic":
        return "simulation"
    if observations >= 3 or (best_rank is not None and best_rank <= 3):
        return "priority"
    if best_rank is not None and best_rank <= 10:
        return "standard"
    return "low"


def capture_completed_scan(
    scan_id: int, *, dry_run: bool = False, operator_scope: str | None = None,
) -> dict:
    """Retain eligible competitors from completed Express or manual Live scans."""

    scan = db.get_scan(scan_id)
    if not scan or scan["status"] != "done":
        return {"captured": 0, "reason": "scan_not_done"}
    provider = str(scan.get("result_provider") or "unknown")
    if provider not in _LICENSE_LABELS:
        return {"captured": 0, "reason": "provider_not_eligible"}
    if provider != "simulator" and not prospecting_storage_approved():
        return {"captured": 0, "reason": "prospecting_use_not_approved"}

    with db.connect() as connection:
        connection.execute("BEGIN" if dry_run else "BEGIN IMMEDIATE")
        diagnostic = connection.execute(
            "SELECT d.id, d.lead_id, d.product_id, "
            "b.name AS target_name, b.cid AS target_cid, b.place_id AS target_place_id "
            "FROM commercial_diagnostics d "
            "JOIN commercial_leads l ON l.id = d.lead_id "
            "JOIN businesses b ON b.id = d.business_id "
            "WHERE d.scan_id = ?",
            (scan_id,),
        ).fetchone()
        if provider == "dataforseo_live" and not operator_scope:
            if scan.get("origin") != "web":
                return {"captured": 0, "reason": "not_manual_live"}
            diagnostic = {
                "id": None, "lead_id": None, "target_cid": scan["business_cid"],
                "target_place_id": scan["business_place_id"], "target_name": scan["business_name"],
            }
        elif operator_scope and provider == "dataforseo_standard" and scan["origin"] == "external":
            diagnostic = {
                "id": None, "lead_id": None, "target_cid": scan["business_cid"],
                "target_place_id": scan["business_place_id"], "target_name": scan["business_name"],
            }
        elif operator_scope or not diagnostic or diagnostic["product_id"] != "express":
            return {"captured": 0, "reason": "not_commercial_express"}

        store_coordinates = provider == "simulator" or prospecting_coordinates_approved()

        data_mode = "synthetic" if provider == "simulator" else "authorized"
        export_eligible = int(
            data_mode == "authorized" and prospecting_storage_approved()
        )
        observed_at = scan.get("finished") or db.now()
        grouped: dict[str, dict] = {}
        raw_count = 0
        place_ids_by_cid: dict[str, set[str]] = {}
        cids_by_place_id: dict[str, set[str]] = {}
        extras = {}
        if provider == "dataforseo_live":
            extras = {
                (row["point_row"], row["point_col"]): json.loads(row["results"])
                for row in connection.execute(
                    "SELECT point_row, point_col, results FROM live_prospecting_point_results WHERE scan_id = ?",
                    (scan_id,),
                )
            }
        elif operator_scope:
            extras = {
                (row["point_row"], row["point_col"]): json.loads(row["results"])
                for row in connection.execute(
                    "SELECT point_row, point_col, results FROM standard_prospecting_point_results WHERE scan_id=?",
                    (scan_id,),
                )
            }
        for point in scan.get("points", []):
            if point["status"] != "ok":
                continue
            by_identity: dict[str, dict] = {}
            point_results = point["results"]
            if isinstance(point_results, str):
                point_results = json.loads(point_results or "[]")
            point_results = point_results + extras.get((point["row"], point["col"]), [])
            for result_rank, result in enumerate(
                point_results, start=1
            ):
                if not isinstance(result, dict):
                    continue
                candidate = {**result, "_result_rank": result_rank}
                if _target_match(
                    candidate,
                    point,
                    {
                        "cid": diagnostic["target_cid"],
                        "place_id": diagnostic["target_place_id"],
                        "name": diagnostic["target_name"],
                    },
                ):
                    continue
                identity = _candidate_identity(provider, candidate)
                if identity is None:
                    continue
                identity_type, identity_hash = identity
                if operator_scope and identity_type not in {"cid", "place_id"}:
                    continue
                if operator_scope:
                    identity_hash = hashlib.sha256(
                        json.dumps([operator_scope, identity_hash]).encode()
                    ).hexdigest()
                cid = str(result.get("cid") or "").strip() or None
                place_id = str(result.get("place_id") or "").strip() or None
                if cid and place_id and (operator_scope or provider == "dataforseo_live"):
                    place_ids_by_cid.setdefault(cid, set()).add(place_id)
                    cids_by_place_id.setdefault(place_id, set()).add(cid)
                raw_count += 1
                existing = by_identity.get(identity_hash)
                if existing and existing["result_rank"] <= result_rank:
                    continue
                by_identity[identity_hash] = {
                    "identity_type": identity_type,
                    "identity_hash": identity_hash,
                    "name": str(result.get("name", "")).strip()[:200],
                    "phone": (
                        result.get("phone").strip()
                        if isinstance(result.get("phone"), str)
                        and result.get("phone").strip()
                        else None
                    ),
                    "website": (
                        result.get("url").strip()
                        if isinstance(result.get("url"), str)
                        and result.get("url").strip()
                        else None
                    ),
                    "cid": cid,
                    "place_id": place_id,
                    "address": result.get("address"),
                    "category": result.get("category"),
                    "lat": result.get("lat") if store_coordinates else None,
                    "lng": result.get("lng") if store_coordinates else None,
                    "result_rank": result_rank,
                    "provider_position": (
                        result["position"]
                        if isinstance(result.get("position"), int)
                        and not isinstance(result.get("position"), bool)
                        and result["position"] > 0
                        else None
                    ),
                    "point_row": point["row"],
                    "point_col": point["col"],
                }
            for candidate in by_identity.values():
                current = grouped.get(candidate["identity_hash"])
                if current is None:
                    grouped[candidate["identity_hash"]] = {
                        **candidate,
                        "observations": [
                            (
                                candidate["point_row"],
                                candidate["point_col"],
                                candidate["result_rank"],
                                candidate["provider_position"],
                            )
                        ],
                    }
                else:
                    current["observations"].append(
                        (
                            candidate["point_row"],
                            candidate["point_col"],
                            candidate["result_rank"],
                            candidate["provider_position"],
                        )
                    )
                    for key in ("phone", "website"):
                        if not current[key] and candidate[key]:
                            if candidate[key] is not None:
                                current[key] = candidate[key]
                    if candidate["result_rank"] < current["result_rank"]:
                        for key in (
                            "name",
                            "phone",
                            "website",
                            "cid",
                            "place_id",
                            "address",
                            "category",
                            "lat",
                            "lng",
                            "result_rank",
                        ):
                            if candidate[key] is not None:
                                current[key] = candidate[key]

        conflicting_cids = {cid for cid, aliases in place_ids_by_cid.items() if len(aliases) > 1}
        conflicting_place_ids = {
            place_id for place_id, aliases in cids_by_place_id.items() if len(aliases) > 1
        }
        for cid in conflicting_cids:
            conflicting_place_ids.update(place_ids_by_cid[cid])
        for place_id in conflicting_place_ids:
            conflicting_cids.update(cids_by_place_id[place_id])
        conflicts = 0
        for identity_hash, candidate in list(grouped.items()):
            if candidate["cid"] in conflicting_cids or candidate["place_id"] in conflicting_place_ids:
                del grouped[identity_hash]
                conflicts += 1

        if dry_run:
            return {
                "dry_run": True,
                "captured": 0,
                "raw_candidates": raw_count,
                "distinct_candidate_keys": len(grouped),
                "with_phone": sum(bool(candidate["phone"]) for candidate in grouped.values()),
                "identity_conflicts": conflicts,
            }

        captured = 0
        new_candidates = 0
        previously_known = 0
        seen_ids = set()
        for candidate in grouped.values():
            existing = connection.execute(
                "SELECT * FROM commercial_prospects WHERE identity_hash = ?",
                (candidate["identity_hash"],),
            ).fetchone()
            if provider == "dataforseo_live" or operator_scope:
                matches = connection.execute(
                    "SELECT * FROM commercial_prospects WHERE source_provider = ? "
                    "AND operator_scope IS ? AND (cid = ? OR place_id = ? OR identity_hash = ?)",
                    (provider, operator_scope, candidate["cid"], candidate["place_id"], candidate["identity_hash"]),
                ).fetchall()
                if len(matches) > 1 or (matches and any(
                    matches[0][field] and candidate[field] and matches[0][field] != candidate[field]
                    for field in ("cid", "place_id")
                )):
                    conflicts += 1
                    continue
                if matches:
                    existing = matches[0]
                    candidate["identity_hash"] = existing["identity_hash"]
                    candidate["identity_type"] = existing["identity_type"]
            if existing:
                if existing["id"] not in seen_ids:
                    previously_known += 1
            else:
                new_candidates += 1
            best_rank = min(
                result_rank
                for _, _, result_rank, _ in candidate["observations"]
            )
            connection.execute(
                "INSERT INTO commercial_prospects ("
                "identity_hash, identity_type, source_provider, source_license, operator_scope, "
                "data_mode, storage_authorized, export_eligible, name, phone, website, "
                "cid, place_id, address, category, lat, lng, first_seen_at, last_seen_at, "
                "observation_count, best_rank, qualification"
                ") VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?) "
                "ON CONFLICT(identity_hash) DO UPDATE SET "
                "first_seen_at = MIN(commercial_prospects.first_seen_at, excluded.first_seen_at), "
                "last_seen_at = MAX(commercial_prospects.last_seen_at, excluded.last_seen_at), "
                "cid = COALESCE(commercial_prospects.cid, excluded.cid), "
                "place_id = COALESCE(commercial_prospects.place_id, excluded.place_id), "
                "best_rank = CASE WHEN commercial_prospects.best_rank IS NULL "
                "THEN excluded.best_rank WHEN excluded.best_rank IS NULL "
                "THEN commercial_prospects.best_rank ELSE MIN(commercial_prospects.best_rank, excluded.best_rank) END, "
                "export_eligible = MAX(commercial_prospects.export_eligible, excluded.export_eligible), "
                "phone = COALESCE(commercial_prospects.phone, excluded.phone), "
                "website = COALESCE(commercial_prospects.website, excluded.website), "
                "address = COALESCE(commercial_prospects.address, excluded.address), "
                "category = COALESCE(commercial_prospects.category, excluded.category), "
                "lat = COALESCE(commercial_prospects.lat, excluded.lat), "
                "lng = COALESCE(commercial_prospects.lng, excluded.lng)",
                (
                    candidate["identity_hash"],
                    candidate["identity_type"],
                    provider,
                    _LICENSE_LABELS[provider],
                    operator_scope,
                    data_mode,
                    export_eligible,
                    candidate["name"],
                    candidate["phone"],
                    candidate["website"],
                    candidate["cid"],
                    candidate["place_id"],
                    candidate["address"],
                    candidate["category"],
                    candidate["lat"],
                    candidate["lng"],
                    observed_at,
                    observed_at,
                    best_rank,
                    _qualification(data_mode, 0, best_rank),
                ),
            )
            prospect = connection.execute(
                "SELECT id FROM commercial_prospects WHERE identity_hash = ?",
                (candidate["identity_hash"],),
            ).fetchone()
            seen_ids.add(prospect["id"])
            for point_row, point_col, result_rank, provider_position in candidate["observations"]:
                inserted = connection.execute(
                    "INSERT OR IGNORE INTO commercial_prospect_observations ("
                    "prospect_id, lead_id, diagnostic_id, scan_id, keyword, point_row, "
                    "point_col, result_rank, provider_position, record_status, "
                    "source_provider, observed_at"
                    ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        prospect["id"],
                        diagnostic["lead_id"],
                        diagnostic["id"],
                        scan_id,
                        scan["keyword"],
                        point_row,
                        point_col,
                        result_rank,
                        provider_position,
                        "previously_known" if existing else "new",
                        provider,
                        observed_at,
                    ),
                )
                if inserted.rowcount:
                    captured += 1
                    connection.execute(
                        "UPDATE commercial_prospects SET observation_count = "
                        "observation_count + 1 WHERE id = ?",
                        (prospect["id"],),
                    )
            updated_prospect = connection.execute(
                "SELECT observation_count, best_rank FROM commercial_prospects WHERE id = ?",
                (prospect["id"],),
            ).fetchone()
            connection.execute(
                "UPDATE commercial_prospects SET qualification = ? WHERE id = ?",
                (
                    _qualification(
                        data_mode,
                        updated_prospect["observation_count"],
                        updated_prospect["best_rank"],
                    ),
                    prospect["id"],
                ),
            )
        if provider == "dataforseo_live":
            connection.execute(
                "INSERT OR IGNORE INTO live_prospecting_captures (scan_id, raw_count, captured_at) "
                "VALUES (?, ?, ?)", (scan_id, raw_count, db.now()),
            )
        return {
            "captured": captured,
            "unique_candidates": len(seen_ids),
            "identity_conflicts": conflicts,
            "new_candidates": new_candidates,
            "previously_known": previously_known,
            "data_mode": data_mode,
            "export_eligible": bool(export_eligible),
        }


def historical_live_page(
    *, scan_ids: list[int], business_id: int | None, start: str | None,
    end: str | None, after_id: int, through_id: int | None, limit: int, dry_run: bool,
) -> dict:
    """Recover one bounded page of already stored manual Live data."""
    clauses = ["status = 'done'", "origin = 'web'", "result_provider = 'dataforseo_live'",
               "finished IS NOT NULL", "id > ?", "id <= ?"]
    with db.connect() as connection:
        if through_id is None:
            through_id = connection.execute("SELECT COALESCE(MAX(id), 0) FROM scans").fetchone()[0]
        args = [after_id, through_id]
        if scan_ids:
            clauses.append(f"id IN ({','.join('?' for _ in scan_ids)})")
            args.extend(scan_ids)
        if business_id is not None:
            clauses.append("business_id = ?")
            args.append(business_id)
        for operator, value in ((">=", start), ("<", end)):
            if value is not None:
                clauses.append(f"date(finished) {operator} ?")
                args.append(value)
        ids = [row[0] for row in connection.execute(
            f"SELECT id FROM scans WHERE {' AND '.join(clauses)} ORDER BY id LIMIT ?",
            (*args, limit + 1),
        )]
    page = ids[:limit]
    return {
        "dry_run": dry_run,
        "through_id": through_id,
        "next_after_id": page[-1] if len(ids) > limit else None,
        "items": [
            {"scan_id": scan_id, **capture_completed_scan(scan_id, dry_run=dry_run)}
            for scan_id in page
        ],
    }


def _observation_scope(scan_id: int | None, keyword: str | None) -> tuple[str, list]:
    clauses = []
    parameters = []
    if scan_id is not None:
        clauses.append("obs.scan_id = ?")
        parameters.append(scan_id)
    if keyword:
        clauses.append("obs.keyword = ? COLLATE NOCASE")
        parameters.append(keyword)
    return "".join(f" AND {clause}" for clause in clauses), parameters


def list_prospects(
    *,
    query: str = "",
    qualification: str | None = None,
    provider: str | None = None,
    export_eligible: bool | None = None,
    limit: int = 200,
    offset: int = 0,
    category: str | None = None,
    scan_id: int | None = None,
    keyword: str | None = None,
    contact: str | None = None,
    summary: dict | None = None,
    operator_scope: str | None = None,
    selected_ids: list[int] | None = None,
    export_only: bool = False,
    include_authorized: bool = True,
) -> list[dict]:
    clauses = ["(p.operator_scope IS NULL OR p.operator_scope = ?)"]
    parameters: list[object] = [operator_scope]
    if not include_authorized:
        clauses.append("p.data_mode = 'synthetic'")
    if selected_ids:
        clauses.append(f"p.id IN ({','.join('?' for _ in selected_ids)})")
        parameters.extend(selected_ids)
    if export_only:
        clauses.append("p.storage_authorized = 1 AND p.data_mode = 'authorized' AND p.export_eligible = 1")

    if query:
        clauses.append("(p.name LIKE ? ESCAPE '\\' OR p.address LIKE ? ESCAPE '\\')")
        escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        parameters.extend((f"%{escaped}%", f"%{escaped}%"))
    if qualification:
        clauses.append("p.qualification = ?")
        parameters.append(qualification)
    if provider:
        clauses.append("p.source_provider = ?")
        parameters.append(provider)
    if export_eligible is not None:
        clauses.append("p.export_eligible = ?")
        parameters.append(int(export_eligible))
    if category:
        clauses.append("p.category = ? COLLATE NOCASE")
        parameters.append(category)
    if contact in {"mobile", "landline"}:
        clauses.append("prospect_phone_type(p.phone) = ?")
        parameters.append(contact)
    elif contact == "phone":
        clauses.append("p.phone IS NOT NULL AND p.phone <> ''")
    elif contact == "website":
        clauses.append("p.website IS NOT NULL AND p.website <> ''")
    elif contact == "none":
        clauses.append("COALESCE(p.phone, '') = '' AND COALESCE(p.website, '') = ''")
    scope, observation_parameters = _observation_scope(scan_id, keyword)
    observation_counts = (
        "WITH observation_counts AS (SELECT obs.prospect_id, COUNT(*) AS observation_count, "
        "COUNT(DISTINCT obs.diagnostic_id) AS diagnostics_seen, MIN(obs.result_rank) AS best_rank "
        "FROM commercial_prospect_observations obs WHERE 1 = 1"
        f"{scope} GROUP BY obs.prospect_id) "
    )
    join_type = "JOIN" if scope else "LEFT JOIN"
    prospects = f"FROM commercial_prospects p {join_type} observation_counts counts ON counts.prospect_id = p.id"
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with db.connect() as connection:
        connection.create_function("prospect_phone_type", 1, phone_type, deterministic=True)
        if summary is not None:
            totals = connection.execute(
                observation_counts + "SELECT COUNT(*) AS unique_companies, "
                "COUNT(NULLIF(p.phone, '')) AS with_phone, "
                "COUNT(CASE WHEN prospect_phone_type(p.phone) = 'mobile' THEN 1 END) AS mobile, "
                "COUNT(CASE WHEN prospect_phone_type(p.phone) = 'landline' THEN 1 END) AS landline, "
                "COUNT(NULLIF(p.website, '')) AS with_website, "
                "COUNT(CASE WHEN p.export_eligible = 1 AND p.storage_authorized = 1 AND p.data_mode = 'authorized' THEN 1 END) AS export_eligible, "
                f"COALESCE(SUM(counts.observation_count), 0) AS observations {prospects} {where}",
                (*observation_parameters, *parameters),
            ).fetchone()
            summary.update(dict(totals))
            if not prospecting_storage_approved():
                summary["export_eligible"] = 0
            summary["live_raw_records"] = (
                connection.execute(
                    "SELECT COALESCE(SUM(raw_count), 0) FROM live_prospecting_captures"
                ).fetchone()[0] if include_authorized else 0
            )
        items = [
            dict(row)
            for row in connection.execute(
                observation_counts
                + "SELECT p.*, COALESCE(counts.diagnostics_seen, 0) AS diagnostics_seen, "
                "COALESCE(counts.observation_count, 0) AS scoped_observation_count, "
                f"counts.best_rank AS scoped_best_rank {prospects} {where} "
                "ORDER BY p.last_seen_at DESC, p.id DESC LIMIT ? OFFSET ?",
                (*observation_parameters, *parameters, limit, offset),
            )
        ]
        _attach_provider_positions(connection, items, scan_id=scan_id, keyword=keyword)
        for item in items:
            item.pop("operator_scope", None)
            item["export_eligible"] = bool(item["export_eligible"] and item["storage_authorized"]
                                           and item["data_mode"] == "authorized"
                                           and prospecting_storage_approved())
            item["phone_type"] = phone_type(item["phone"])
            observation_count = item.pop("scoped_observation_count")
            best_rank = item.pop("scoped_best_rank")
            if scope:
                item["observation_count"] = observation_count
                item["best_rank"] = best_rank
            latest = connection.execute(
                "SELECT obs.scan_id, obs.keyword, obs.observed_at, obs.record_status, c.captured_at "
                "FROM commercial_prospect_observations obs "
                "LEFT JOIN live_prospecting_captures c ON c.scan_id = obs.scan_id "
                f"WHERE obs.prospect_id = ?{scope} "
                "ORDER BY obs.observed_at DESC, obs.id DESC LIMIT 1",
                (item["id"], *observation_parameters),
            ).fetchone()
            item["record_status"] = None
            if latest:
                item.update(dict(latest))
                if scope:
                    item["last_seen_at"] = latest["observed_at"]
        return items


def prospect_history(prospect_id: int, operator_scope: str, offset: int) -> dict | None:
    with db.connect() as connection:
        prospect = connection.execute("""
            SELECT id, name, cid, place_id FROM commercial_prospects
            WHERE id=? AND (operator_scope IS NULL OR operator_scope=?)
        """, (prospect_id, operator_scope)).fetchone()
        if not prospect:
            return None
        stats = connection.execute("""
            SELECT count(*) AS observations, min(obs.provider_position) AS best_position,
                   avg(obs.provider_position) AS mean_position,
                   count(CASE WHEN obs.result_rank <= 3 THEN 1 END) AS top_3,
                   count(CASE WHEN obs.result_rank <= 10 THEN 1 END) AS top_10,
                   count(CASE WHEN obs.result_rank <= 20 THEN 1 END) AS top_20
            FROM commercial_prospect_observations obs WHERE obs.prospect_id=?
        """, (prospect_id,)).fetchone()
        items = [dict(row) for row in connection.execute("""
            SELECT obs.scan_id, b.name AS origin_business, obs.keyword, obs.point_row, obs.point_col,
                   obs.result_rank, obs.provider_position, obs.observed_at, s.grid_size
            FROM commercial_prospect_observations obs
            JOIN scans s ON s.id=obs.scan_id JOIN businesses b ON b.id=s.business_id
            WHERE obs.prospect_id=? ORDER BY obs.observed_at DESC, obs.id DESC LIMIT 50 OFFSET ?
        """, (prospect_id, offset))]
        presence = [dict(row) for row in connection.execute("""
            SELECT obs.scan_id, s.grid_size, s.total AS grid_points, count(*) AS observed_points,
                   count(CASE WHEN obs.result_rank<=20 THEN 1 END) AS diagnostic_points
            FROM commercial_prospect_observations obs JOIN scans s ON s.id=obs.scan_id
            WHERE obs.prospect_id=? GROUP BY obs.scan_id,s.grid_size,s.total
            ORDER BY obs.scan_id DESC LIMIT 50
        """, (prospect_id,))]
        rating = None
        for entry in items:
            stored = connection.execute("""
                SELECT pt.results, extra.results FROM points pt
                LEFT JOIN standard_prospecting_point_results extra
                    ON extra.scan_id=pt.scan_id AND extra.point_row=pt.row AND extra.point_col=pt.col
                WHERE pt.scan_id=? AND pt.row=? AND pt.col=?
            """, (entry["scan_id"], entry["point_row"], entry["point_col"])).fetchone()
            if not stored:
                continue
            results = json.loads(stored[0] or "[]") + json.loads(stored[1] or "[]")
            index = entry["result_rank"] - 1
            if index >= len(results) or not isinstance(results[index], dict):
                continue
            result = results[index]
            if not any(prospect[key] and str(result.get(key) or "") == prospect[key]
                       for key in ("cid", "place_id")):
                continue
            if result.get("rating") is not None or result.get("reviews") is not None:
                rating = {"rating": result.get("rating"), "reviews": result.get("reviews")}
                break
    return {"name": prospect["name"], "cid": prospect["cid"], "place_id": prospect["place_id"],
            "summary": dict(stats), "items": items, "presence": presence, "rating": rating}


def list_leads(
    *,
    query: str = "",
    marketing_consent: bool | None = None,
    limit: int = 200,
) -> list[dict]:
    clauses = []
    parameters: list[object] = []
    if query:
        clauses.append("(business_name LIKE ? ESCAPE '\\' OR city LIKE ? ESCAPE '\\' OR contact_name LIKE ? ESCAPE '\\')")
        escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        parameters.extend((f"%{escaped}%", f"%{escaped}%", f"%{escaped}%"))
    if marketing_consent is not None:
        clauses.append("marketing_consent = ?")
        parameters.append(int(marketing_consent))
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with db.connect() as connection:
        return [
            dict(row)
            for row in connection.execute(
                "SELECT * FROM commercial_leads "
                f"{where} ORDER BY created_at DESC, id DESC LIMIT ?",
                (*parameters, limit),
            )
        ]


def exportable_prospects() -> list[dict]:
    if not prospecting_storage_approved():
        return []
    with db.connect() as connection:
        items = [
            dict(row)
            for row in connection.execute(
                "SELECT id, name, phone, website, address, category, place_id, cid, "
                "first_seen_at, last_seen_at, observation_count, best_rank, qualification, "
                "source_provider, (SELECT latest.record_status "
                "FROM commercial_prospect_observations latest "
                "WHERE latest.prospect_id = commercial_prospects.id "
                "ORDER BY latest.observed_at DESC, latest.id DESC LIMIT 1) AS record_status "
                "FROM commercial_prospects "
                "WHERE storage_authorized = 1 AND export_eligible = 1 "
                "AND data_mode = 'authorized' AND operator_scope IS NULL "
                "ORDER BY last_seen_at DESC, name"
            )
        ]
        _attach_provider_positions(connection, items)
        for item in items:
            item["phone_type"] = phone_type(item["phone"])
            item["best_rank_in_any_point"] = item["best_rank"]
        return items


def _attach_provider_positions(
    connection, items: list[dict], *, scan_id: int | None = None, keyword: str | None = None,
) -> None:
    if not items:
        return
    by_id = {item["id"]: item for item in items}
    ids = list(by_id)
    scope, parameters = _observation_scope(scan_id, keyword)
    for offset in range(0, len(ids), 500):
        batch = ids[offset : offset + 500]
        placeholders = ",".join("?" for _ in batch)
        observations = connection.execute(
            "SELECT prospect_id, point_row, point_col, provider_position "
            "FROM commercial_prospect_observations obs "
            f"WHERE prospect_id IN ({placeholders}) AND provider_position IS NOT NULL{scope} "
            "ORDER BY point_row, point_col, id",
            (*batch, *parameters),
        )
        positions: dict[int, list[dict[str, int]]] = {}
        for observation in observations:
            positions.setdefault(observation["prospect_id"], []).append(
                {
                    "point_row": observation["point_row"],
                    "point_col": observation["point_col"],
                    "position": observation["provider_position"],
                }
            )
        for prospect_id in batch:
            by_id[prospect_id]["provider_positions_by_point"] = json.dumps(
                positions.get(prospect_id, []),
                ensure_ascii=False,
                separators=(",", ":"),
            )


def exportable_leads() -> list[dict]:
    with db.connect() as connection:
        return [
            dict(row)
            for row in connection.execute(
                "SELECT business_name, city, state, contact_name, email, whatsapp, "
                "campaign_id, created_at, marketing_consent "
                "FROM commercial_leads WHERE privacy_acknowledged = 1 "
                "AND marketing_consent = 1 ORDER BY created_at DESC"
            )
        ]


def live_depth_configuration() -> dict:
    with db.connect() as connection:
        row = connection.execute(
            "SELECT depth, operator_id, changed_at FROM live_prospecting_depth_changes ORDER BY id DESC LIMIT 1"
        ).fetchone()
    return dict(row) if row else {"depth": 20, "operator_id": None, "changed_at": None}


def set_live_depth(depth: int, operator_id: str) -> dict:
    changed_at = db.now()
    with db.connect() as connection:
        connection.execute(
            "INSERT INTO live_prospecting_depth_changes (depth, operator_id, changed_at) VALUES (?, ?, ?)",
            (depth, operator_id, changed_at),
        )
    return {"depth": depth, "operator_id": operator_id, "changed_at": changed_at}


def phone_type(value: str | None) -> str | None:
    if not value:
        return None
    digits = re.sub(r"\D", "", value)
    if value.strip().startswith("+") and not value.strip().startswith("+55"):
        return "other"
    if digits.startswith("55") and len(digits) in (12, 13):
        digits = digits[2:]
    if len(digits) == 11 and digits[2] == "9":
        return "mobile"
    if len(digits) == 10 and digits[2] in "2345":
        return "landline"
    return "other"


def prospecting_coordinates_approved() -> bool:
    return os.environ.get("ZURI_GOOGLE_COORDINATE_STORAGE_APPROVED", "").strip().lower() in {
        "1", "true", "yes", "on",
    }
