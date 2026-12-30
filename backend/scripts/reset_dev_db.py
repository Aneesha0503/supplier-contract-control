"""Single-command SCC V4 local/dev database reset, apply, and parity verification.

Usage (from backend/ directory):
    python scripts/reset_dev_db.py                        # Reset supplier_contract_control
    python scripts/reset_dev_db.py --db supplier_contract_control_test
    python scripts/reset_dev_db.py --verify-only          # Read-only parity check (no reset)
    python scripts/reset_dev_db.py --seed                 # Reset + run app.seed.seed_database()

Safety:
    - Refuses to reset any database whose name contains 'prod' or 'production'.
    - Runs under DATABASE_ADMIN_URL (postgres DBA role) so scc_app stays least-privilege.
    - Verifies 100% ORM vs. DB vs. db_privileges parity, forced RLS, triggers, and correlation_links.
"""

from __future__ import annotations

import argparse
import importlib
import os
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

import sqlalchemy as sa
from sqlalchemy import text

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.database import Base  # noqa: E402
from app.core.db_privileges import TABLE_PRIVILEGE_POLICY  # noqa: E402


def _import_all_models() -> None:
    import app.models  # noqa: F401

    models_dir = BACKEND_DIR / "app" / "models"
    for mp in sorted(models_dir.glob("*.py")):
        if mp.name != "__init__.py":
            importlib.import_module(f"app.models.{mp.stem}")


def verify_schema_parity(admin_url: str) -> dict:
    """Run read-only parity verification between ORM, db_privileges, and PostgreSQL."""
    _import_all_models()
    orm_tables = set(Base.metadata.tables.keys())
    priv_tables = {p.table_name for p in TABLE_PRIVILEGE_POLICY}

    engine = sa.create_engine(admin_url)
    try:
        with engine.connect() as conn:
            db_name = conn.execute(text("SELECT current_database()")).scalar_one()
            revs = [r[0] for r in conn.execute(text("SELECT version_num FROM public.alembic_version")).fetchall()]
            db_tables = {
                r[0]
                for r in conn.execute(
                    text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
                ).fetchall()
            }
            app_tables = db_tables - {"alembic_version"}
            rls_rows = conn.execute(
                text(
                    "SELECT relname, relrowsecurity, relforcerowsecurity "
                    "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname = 'public' AND c.relkind = 'r'"
                )
            ).fetchall()
            funcs = [
                r[0]
                for r in conn.execute(
                    text(
                        "SELECT proname FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
                        "WHERE n.nspname = 'public' AND p.prokind = 'f'"
                    )
                ).fetchall()
            ]
            trigs = conn.execute(
                text(
                    "SELECT DISTINCT event_object_table, trigger_name "
                    "FROM information_schema.triggers WHERE trigger_schema = 'public'"
                )
            ).fetchall()

            db_cols: dict[str, dict[str, bool]] = defaultdict(dict)
            for tbl, col, nullable in conn.execute(
                text(
                    "SELECT table_name, column_name, is_nullable "
                    "FROM information_schema.columns WHERE table_schema = 'public'"
                )
            ).fetchall():
                db_cols[tbl][col] = nullable == "YES"

            orm_only_cols = []
            db_only_cols = []
            null_mismatches = []
            for tname in sorted(orm_tables & app_tables):
                ocols = {c.name: c for c in Base.metadata.tables[tname].columns}
                dcols = db_cols[tname]
                for c in sorted(set(ocols) - set(dcols)):
                    orm_only_cols.append(f"{tname}.{c}")
                for c in sorted(set(dcols) - set(ocols)):
                    db_only_cols.append(f"{tname}.{c}")
                for c in sorted(set(ocols) & set(dcols)):
                    if bool(ocols[c].nullable) != bool(dcols[c]):
                        null_mismatches.append(f"{tname}.{c}")
    finally:
        engine.dispose()

    unforced_rls = [r[0] for r in rls_rows if r[1] and not r[2]]
    forced_rls = [r[0] for r in rls_rows if r[1] and r[2]]

    errors = []
    if orm_tables != priv_tables:
        errors.append(f"ORM vs db_privileges mismatch: {orm_tables ^ priv_tables}")
    if orm_tables != app_tables:
        errors.append(f"ORM vs DB table mismatch: orm-db={orm_tables - app_tables}, db-orm={app_tables - orm_tables}")
    if orm_only_cols or db_only_cols or null_mismatches:
        errors.append(
            f"Column parity errors: orm_only={orm_only_cols[:5]}, db_only={db_only_cols[:5]}, null={null_mismatches[:5]}"
        )
    if unforced_rls:
        errors.append(f"Unforced RLS tables detected: {unforced_rls}")
    if "correlation_links" not in app_tables:
        errors.append("CRITICAL: public.correlation_links is missing!")
    if revs != ["0001_v4_baseline"]:
        errors.append(f"Unexpected alembic_version: {revs} (expected ['0001_v4_baseline'])")

    summary = {
        "db_name": db_name,
        "alembic_version": revs,
        "app_tables": len(app_tables),
        "rls_forced": len(forced_rls),
        "rls_unforced": len(unforced_rls),
        "functions": len(funcs),
        "triggers": len(trigs),
        "correlation_links_present": "correlation_links" in app_tables,
        "errors": errors,
    }
    return summary


def reset_and_apply_baseline(db_name: str, host: str, port: int, admin_user: str, admin_password: str, seed: bool) -> None:
    if "prod" in db_name.lower():
        raise SystemExit(f"REFUSED: Will not reset production-named database '{db_name}'.")

    admin_url = f"postgresql+psycopg://{admin_user}:{admin_password}@{host}:{port}/{db_name}"
    engine = sa.create_engine(admin_url)
    try:
        with engine.begin() as conn:
            conn.execute(text("DROP SCHEMA public CASCADE"))
            conn.execute(text("CREATE SCHEMA public"))
            conn.execute(text("REVOKE CREATE ON SCHEMA public FROM PUBLIC"))
    finally:
        engine.dispose()

    env = {**os.environ, "DATABASE_URL": admin_url}
    alembic_exe = Path(sys.executable).parent / ("alembic.exe" if os.name == "nt" else "alembic")
    res = subprocess.run(
        [str(alembic_exe), "upgrade", "head"],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        print("ALEMBIC STDOUT:\n", res.stdout)
        print("ALEMBIC STDERR:\n", res.stderr)
        raise SystemExit(f"alembic upgrade head failed with code {res.returncode}")

    if seed:
        os.environ["DATABASE_URL"] = admin_url
        from app.core.database import create_db_engine
        from sqlalchemy.orm import sessionmaker
        from app.seed import seed_database

        s_eng = create_db_engine(admin_url)
        SessionLocal = sessionmaker(bind=s_eng)
        try:
            with SessionLocal() as session:
                seed_database(session)
        finally:
            s_eng.dispose()

    summary = verify_schema_parity(admin_url)
    print(f"VERIFIED {summary['db_name']}: rev={summary['alembic_version']} tables={summary['app_tables']} "
          f"rls_forced={summary['rls_forced']} funcs={summary['functions']} trgs={summary['triggers']} "
          f"correlation_links={summary['correlation_links_present']}")
    if summary["errors"]:
        for err in summary["errors"]:
            print("PARITY ERROR:", err)
        raise SystemExit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Reset/verify SCC single V4 baseline database.")
    parser.add_argument("--db", default="supplier_contract_control")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5432)
    parser.add_argument("--user", default="postgres")
    parser.add_argument("--password", default=os.environ.get("PGPASSWORD", "postgres"))
    parser.add_argument("--seed", action="store_true")
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()

    admin_url = f"postgresql+psycopg://{args.user}:{args.password}@{args.host}:{args.port}/{args.db}"
    if args.verify_only:
        summary = verify_schema_parity(admin_url)
        print(summary)
        if summary["errors"]:
            raise SystemExit(1)
        return

    reset_and_apply_baseline(args.db, args.host, args.port, args.user, args.password, args.seed)


if __name__ == "__main__":
    main()
