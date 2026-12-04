"""One-time, fail-safe copy of the recruitment SQLite store into PostgreSQL.

Usage:
  RECRUITMENT_DATABASE_URL='postgresql://...' python scripts/migrate_recruitment_sqlite_to_postgres.py /path/to/recruitment.sqlite3

The destination must be initialized and all recruitment tables must be empty.
The script never deletes or modifies the source SQLite database.
"""
from __future__ import annotations

import os
import sqlite3
import sys
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

TABLES = (
    "recruiters",
    "jobs",
    "applications",
    "recruiter_sessions",
    "candidate_report_tokens",
    "recruitment_audit",
)
SEQUENCE_TABLES = ("recruiters", "jobs", "applications", "recruitment_audit")


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: python scripts/migrate_recruitment_sqlite_to_postgres.py <sqlite-file>")
        return 2
    source_path = Path(sys.argv[1]).expanduser()
    database_url = os.getenv("RECRUITMENT_DATABASE_URL")
    if not database_url:
        print("RECRUITMENT_DATABASE_URL is required; no data was changed.")
        return 2
    if not source_path.is_file():
        print(f"SQLite source file not found: {source_path}; no data was changed.")
        return 2

    # Ensure destination tables exist using the same schema initialization as the app.
    from recruitment import init_recruitment_store
    init_recruitment_store()

    with sqlite3.connect(f"file:{source_path.resolve()}?mode=ro", uri=True) as source:
        source.row_factory = sqlite3.Row
        source_tables = {
            row[0] for row in source.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        missing = set(TABLES) - source_tables
        if missing:
            print(f"Source is missing expected tables {sorted(missing)}; no data was changed.")
            return 2

        with psycopg.connect(
            database_url.replace("postgres://", "postgresql://", 1),
            row_factory=dict_row,
            connect_timeout=10,
        ) as target:
            with target.transaction():
                target_counts = {
                    table: target.execute(
                        sql.SQL("SELECT COUNT(*) AS n FROM {}").format(sql.Identifier(table))
                    ).fetchone()["n"]
                    for table in TABLES
                }
                if any(target_counts.values()):
                    print("Destination is not empty; refusing to import to prevent duplicates or overwrite.")
                    return 2

                imported = {}
                for table in TABLES:
                    source_columns = [
                        row[1] for row in source.execute(
                            f"PRAGMA table_info({table})"
                        ).fetchall()
                    ]
                    target_columns = [
                        row["column_name"] for row in target.execute(
                            """SELECT column_name FROM information_schema.columns
                               WHERE table_schema=current_schema() AND table_name=%s
                               ORDER BY ordinal_position""",
                            (table,),
                        ).fetchall()
                    ]
                    columns = [column for column in target_columns if column in source_columns]
                    if not columns:
                        raise RuntimeError(f"No common columns found for {table}.")
                    rows = source.execute(
                        f"SELECT {', '.join(chr(34) + c + chr(34) for c in columns)} FROM {table}"
                    ).fetchall()
                    if rows:
                        statement = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
                            sql.Identifier(table),
                            sql.SQL(", ").join(map(sql.Identifier, columns)),
                            sql.SQL(", ").join(sql.Placeholder() for _ in columns),
                        )
                        target.executemany(
                            statement,
                            [tuple(row[column] for column in columns) for row in rows],
                        )
                    imported[table] = len(rows)

                for table in SEQUENCE_TABLES:
                    target.execute(
                        """SELECT setval(
                             pg_get_serial_sequence(%s, 'id'),
                             GREATEST(COALESCE((SELECT MAX(id) FROM """
                        + table
                        + """), 1),
                             COALESCE((SELECT MAX(id) FROM """
                        + table
                        + """), 1) > 0
                           )""",
                        (table,),
                    )

            print("Migration completed. Imported row counts:")
            for table, count in imported.items():
                print(f"  {table}: {count}")
            print("Source SQLite database was opened read-only and was not modified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
