"""
Copy every row from the local SQLite DB (backend/kisansetu.db) into the Postgres database
named by DATABASE_URL — e.g. Neon. Creates any missing tables first.

    cd backend
    $env:DATABASE_URL = "postgresql://...neon.tech/neondb?sslmode=require"   # direct (non -pooler) URL
    venv\\Scripts\\python -m scripts.sqlite_to_neon

Refuses to run if the target already holds rows, so it can't create duplicates; pass
--truncate to empty the target tables first.
"""
import argparse
import os
import sys
from pathlib import Path

from sqlalchemy import Integer, create_engine, func, select, text

BACKEND_DIR = Path(__file__).resolve().parent.parent
SQLITE_PATH = BACKEND_DIR / "kisansetu.db"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", default=str(SQLITE_PATH), help="SQLite file to copy from")
    parser.add_argument("--truncate", action="store_true", help="empty the target tables before copying")
    args = parser.parse_args()

    target_url = os.environ.get("DATABASE_URL", "")
    if target_url.startswith("postgres://"):
        target_url = "postgresql://" + target_url[len("postgres://"):]
    if not target_url or target_url.startswith("sqlite"):
        print("Set DATABASE_URL to the target Postgres (Neon) connection string first.")
        return 1
    if not Path(args.source).exists():
        print(f"Source SQLite file not found: {args.source}")
        return 1

    # Importing the models registers every table on Base.metadata.
    from app.core.database import Base
    import app.models  # noqa: F401

    src = create_engine(f"sqlite:///{args.source}")
    dst = create_engine(target_url)
    tables = Base.metadata.sorted_tables  # parents before children, so foreign keys resolve
    Base.metadata.create_all(bind=dst)

    with src.connect() as s, dst.begin() as d:
        if args.truncate:
            names = ", ".join(f'"{t.name}"' for t in tables)
            d.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
        else:
            filled = [t.name for t in tables if d.execute(select(func.count()).select_from(t)).scalar()]
            if filled:
                print(f"Target already has rows in: {', '.join(filled)}. Re-run with --truncate to replace them.")
                return 1

        src_tables = set(s.execute(text("SELECT name FROM sqlite_master WHERE type='table'")).scalars())
        for table in tables:
            if table.name not in src_tables:
                print(f"  {table.name:24} (not in source, skipped)")
                continue
            # Read only the columns both sides have, through the model's types, so SQLite's
            # 0/1 booleans and text datetimes arrive in Postgres as real booleans/timestamps.
            src_cols = {row[1] for row in s.execute(text(f'PRAGMA table_info("{table.name}")'))}
            cols = [c for c in table.columns if c.name in src_cols]
            rows = [dict(r._mapping) for r in s.execute(select(*cols))]
            if rows:
                d.execute(table.insert(), rows)
            print(f"  {table.name:24} {len(rows)} rows")

        # Move each serial id sequence past the copied ids, or the next insert collides.
        for table in tables:
            pk = list(table.primary_key.columns)
            if len(pk) == 1 and isinstance(pk[0].type, Integer):
                col = pk[0].name
                seq = d.execute(text("SELECT pg_get_serial_sequence(:t, :c)"), {"t": table.name, "c": col}).scalar()
                if seq:
                    d.execute(
                        text(f'SELECT setval(:seq, COALESCE((SELECT MAX("{col}") FROM "{table.name}"), 0) + 1, false)'),
                        {"seq": seq},
                    )

    print("Done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
