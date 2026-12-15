"""Read-only aggregate of the retained, authorized prospect inventory."""

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from . import db
from .commercial import prospecting_storage_approved


def summarize(operator: str, path: Path | None = None) -> dict:
    if not prospecting_storage_approved():
        raise PermissionError("Uso dos dados de prospecção não autorizado.")
    uri = (path or db.DB_PATH).resolve().as_uri() + "?mode=ro"
    scope = "(p.operator_scope IS NULL OR p.operator_scope = ?) AND p.storage_authorized=1 AND p.data_mode='authorized'"
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA query_only=ON")
        connection.execute("BEGIN")
        totals = connection.execute(f"""
            SELECT count(*) AS companies, count(nullif(p.phone,'')) AS with_phone,
                count(nullif(p.website,'')) AS with_website,
                count(CASE WHEN nullif(p.phone,'') IS NOT NULL
                    AND nullif(p.website,'') IS NOT NULL THEN 1 END) AS with_both,
                count(CASE WHEN nullif(p.website,'') IS NULL THEN 1 END) AS without_website,
                count(CASE WHEN p.export_eligible=1 THEN 1 END) AS exportable
            FROM commercial_prospects p WHERE {scope}
        """, (operator,)).fetchone()
        dimensions = {}
        for name, field in (("provider", "p.source_provider"), ("category", "p.category"),
                            ("keyword", "obs.keyword")):
            dimensions[name] = [dict(row) for row in connection.execute(f"""
                SELECT {field} AS label, count(DISTINCT p.id) AS companies,
                       count(DISTINCT obs.scan_id) AS scans, count(obs.id) AS observations
                FROM commercial_prospects p
                LEFT JOIN commercial_prospect_observations obs ON obs.prospect_id=p.id
                WHERE {scope}
                GROUP BY {field} ORDER BY companies DESC, label
            """, (operator,))]
        points = [dict(row) for row in connection.execute(f"""
            WITH retained_scans AS (
                SELECT DISTINCT obs.scan_id FROM commercial_prospect_observations obs
                JOIN commercial_prospects p ON p.id=obs.prospect_id WHERE {scope}
            )
            SELECT s.result_provider AS provider, s.origin, count(DISTINCT s.id) AS scans,
                count(CASE WHEN pt.status='ok' THEN 1 END) AS valid_points,
                count(CASE WHEN pt.status NOT IN ('ok','no_results') THEN 1 END) AS incomplete_points,
                max(coalesce(depth.observed_count,json_array_length(pt.results))) AS max_observed_depth
            FROM retained_scans obs JOIN scans s ON s.id=obs.scan_id
            LEFT JOIN points pt ON pt.scan_id=s.id
            LEFT JOIN standard_prospecting_point_results depth
                ON depth.scan_id=s.id AND depth.point_row=pt.row AND depth.point_col=pt.col
            GROUP BY s.result_provider,s.origin
        """, (operator,))]
    return {"scope": "authorized_retained_observations", "totals": dict(totals),
            "scans": points, "dimensions": dimensions}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--operator", required=True, help="Carteira autorizada para auditoria")
    parser.add_argument("--format", choices=("json", "text"), default="json")
    args = parser.parse_args()
    report = summarize(args.operator)
    if args.format == "json":
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return
    for label, value in report["totals"].items():
        print(f"{label}: {value}")
    for name, rows in (("scans", report["scans"]), *report["dimensions"].items()):
        print(f"\n{name}")
        for row in rows:
            print(" · ".join(f"{key}={value}" for key, value in row.items()))


if __name__ == "__main__":
    main()
