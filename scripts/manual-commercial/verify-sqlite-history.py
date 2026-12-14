"""Compare existing business history in two local SQLite snapshots without exporting rows."""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path


def rows(connection, table, key, values):
    queries = {
        ("businesses", "id"): "SELECT * FROM businesses WHERE id=? ORDER BY id",
        ("scans", "id"): "SELECT * FROM scans WHERE id=? ORDER BY id",
        ("points", "scan_id"): "SELECT * FROM points WHERE scan_id=? ORDER BY id",
        ("external_scans", "scan_id"): "SELECT * FROM external_scans WHERE scan_id=? ORDER BY external_id",
    }
    return [row for value in values for row in connection.execute(queries[table, key], (value,))]


def compare(before, after, name):
    with (
        closing(sqlite3.connect(before.resolve().as_uri() + "?mode=ro", uri=True)) as old,
        closing(sqlite3.connect(after.resolve().as_uri() + "?mode=ro", uri=True)) as new,
    ):
        old.execute("BEGIN")
        new.execute("BEGIN")
        business = old.execute(
            "SELECT id FROM businesses WHERE trim(name)=? COLLATE NOCASE ORDER BY id", (name,)
        ).fetchall()
        if not business:
            raise SystemExit("FAIL: empresa não encontrada no snapshot de referência")
        ids = [row[0] for row in business]
        scans = [row[0] for row in old.execute(
            "SELECT s.id FROM scans s JOIN businesses b ON b.id=s.business_id "
            "WHERE trim(b.name)=? COLLATE NOCASE ORDER BY s.id", (name,)
        )]
        if not scans:
            raise SystemExit("FAIL: não há pesquisas de referência para a empresa")
        checks = (("businesses", "id", ids), ("scans", "id", scans),
                  ("points", "scan_id", scans), ("external_scans", "scan_id", scans))
        counts = {}
        for table, key, values in checks:
            baseline = rows(old, table, key, values)
            if baseline != rows(new, table, key, values):
                raise SystemExit(f"FAIL: histórico existente mudou em {table}")
            counts[table] = len(baseline)
        print("PASS: histórico existente preservado", counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("business_name")
    args = parser.parse_args()
    if args.before.resolve() == args.after.resolve():
        parser.error("informe snapshots distintos")
    compare(args.before, args.after, args.business_name.strip())
