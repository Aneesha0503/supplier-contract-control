"""Safe SCC V4 database parity verifier and guarded local/disposable DB reset tool.

Default behavior is STRICTLY READ-ONLY VERIFICATION (--verify-only is the default).
Destructive schema reset NEVER runs unless ALL safety gates are explicitly satisfied:
  1. Both `--reset` AND `--confirm-reset` are passed.
  2. Target DB is on the explicit disposable/test allowlist (`supplier_contract_control_test`
     or `scc_disp_*`). Resetting the main local dev DB (`supplier_contract_control`)
     additionally requires `--allow-dev-reset` AND takes a verified `pg_dump -Fc` +
     `pg_restore --list` backup before touching the schema.
  3. Connection uses `DATABASE_ADMIN_URL` from the environment (or explicit CLI flags for local dev).

Usage (from backend/ directory):
    python scripts/reset_dev_db.py                                      # Read-only full parity check (DEFAULT)
    python scripts/reset_dev_db.py --db supplier_contract_control_test --reset --confirm-reset
    python scripts/reset_dev_db.py --db supplier_contract_control --reset --confirm-reset --allow-dev-reset --seed
"""

from __future__ import annotations

import argparse
import datetime as dt
import importlib
import os
import shutil
import subprocess
import sys
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlparse

import sqlalchemy as sa
from sqlalchemy import text

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.database import Base  # noqa: E402
from app.core.db_privileges import (  # noqa: E402
    APP_RUNTIME_ROLE,
    POLICY_BY_TABLE,
    TABLE_PRIVILEGE_POLICY,
)

EXPECTED_BASELINE_REVISION = "0001_v4_baseline"

EXPECTED_PUBLIC_FUNCTIONS = frozenset(
    {
        "_scc_assert_lifecycle_tenant_context",
        "_scc_validate_executed_document",
        "prevent_audit_log_mutation",
        "prevent_ck_append_only_mutation",
        "prevent_contract_version_mutation",
        "prevent_corr_append_only_mutation",
        "prevent_doc_correction_mutation",
        "prevent_doc_fact_original_mutation",
        "prevent_doc_review_decision_mutation",
        "prevent_ing_append_only_mutation",
        "prevent_ingestion_event_mutation",
        "prevent_v4_version_mutation",
        "scc_activate_scheduled_contract_version",
        "scc_attach_contract_version_document",
        "scc_supersede_contract_version",
        "scc_terminate_contract_version",
        "validate_contract_version_insert",
    }
)


def _import_all_models() -> None:
    import app.models  # noqa: F401

    models_dir = BACKEND_DIR / "app" / "models"
    for mp in sorted(models_dir.glob("*.py")):
        if mp.name != "__init__.py":
            importlib.import_module(f"app.models.{mp.stem}")


def _normalize_orm_type(col: sa.Column) -> str:
    from sqlalchemy.dialects import postgresql

    t = str(col.type.compile(dialect=postgresql.dialect())).lower()
    if "uuid" in t or col.type.__class__.__name__.lower() == "guid":
        return "uuid"
    if "json" in t:
        return "json"
    if "bool" in t:
        return "boolean"
    if "timestamp" in t or "datetime" in t:
        return "timestamp"
    if "date" in t:
        return "date"
    if "numeric" in t or "decimal" in t:
        return "numeric"
    if "bigint" in t or "int" in t:
        return "integer"
    if "float" in t or "double" in t or "real" in t:
        return "float"
    if "bytea" in t or "binary" in t:
        return "bytea"
    if "vector" in t:
        return "vector"
    return "text"


def _normalize_pg_type(data_type: str, udt_name: str) -> str:
    dt_l = (data_type or "").lower()
    udt_l = (udt_name or "").lower()
    if udt_l == "uuid" or dt_l == "uuid":
        return "uuid"
    if "json" in dt_l or "json" in udt_l:
        return "json"
    if "bool" in dt_l:
        return "boolean"
    if "timestamp" in dt_l:
        return "timestamp"
    if dt_l == "date":
        return "date"
    if "numeric" in dt_l:
        return "numeric"
    if "int" in dt_l:
        return "integer"
    if "double" in dt_l or "real" in dt_l:
        return "float"
    if "bytea" in dt_l:
        return "bytea"
    if udt_l == "vector":
        return "vector"
    return "text"


def verify_schema_parity(admin_url: str) -> dict:
    """Run comprehensive read-only schema parity verification against PostgreSQL catalogs."""
    _import_all_models()
    orm_tables = set(Base.metadata.tables.keys())
    priv_tables = {p.table_name for p in TABLE_PRIVILEGE_POLICY}

    engine = sa.create_engine(admin_url)
    try:
        with engine.connect() as conn:
            db_name = conn.execute(text("SELECT current_database()")).scalar_one()
            pg_version = conn.execute(text("SHOW server_version")).scalar_one()
            revs = [r[0] for r in conn.execute(text("SELECT version_num FROM public.alembic_version")).fetchall()]
            db_tables = {
                r[0]
                for r in conn.execute(
                    text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
                ).fetchall()
            }
            app_tables = db_tables - {"alembic_version"}

            # RLS status & policies
            rls_rows = conn.execute(
                text(
                    "SELECT relname, relrowsecurity, relforcerowsecurity "
                    "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname = 'public' AND c.relkind = 'r'"
                )
            ).fetchall()
            rls_policy_tables = {
                r[0]
                for r in conn.execute(
                    text("SELECT DISTINCT tablename FROM pg_policies WHERE schemaname = 'public'")
                ).fetchall()
            }

            # Constraints & indexes
            fk_count = conn.execute(
                text(
                    "SELECT count(*) FROM pg_constraint c "
                    "JOIN pg_namespace n ON n.oid = c.connamespace "
                    "WHERE n.nspname = 'public' AND c.contype = 'f'"
                )
            ).scalar_one()
            unique_count = conn.execute(
                text(
                    "SELECT count(*) FROM pg_constraint c "
                    "JOIN pg_namespace n ON n.oid = c.connamespace "
                    "WHERE n.nspname = 'public' AND c.contype = 'u'"
                )
            ).scalar_one()
            check_count = conn.execute(
                text(
                    "SELECT count(*) FROM pg_constraint c "
                    "JOIN pg_namespace n ON n.oid = c.connamespace "
                    "WHERE n.nspname = 'public' AND c.contype = 'c'"
                )
            ).scalar_one()
            index_count = conn.execute(
                text("SELECT count(*) FROM pg_indexes WHERE schemaname = 'public'")
            ).scalar_one()

            # Functions & triggers (exact names, not just counts)
            funcs = {
                r[0]
                for r in conn.execute(
                    text(
                        "SELECT proname FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
                        "WHERE n.nspname = 'public' AND p.prokind = 'f'"
                    )
                ).fetchall()
            }
            trigs = sorted(
                {
                    (r[0], r[1])
                    for r in conn.execute(
                        text(
                            "SELECT DISTINCT event_object_table, trigger_name "
                            "FROM information_schema.triggers WHERE trigger_schema = 'public'"
                        )
                    ).fetchall()
                }
            )

            # Live scc_app grants parity
            grant_rows = conn.execute(
                text(
                    "SELECT table_name, privilege_type "
                    "FROM information_schema.role_table_grants "
                    "WHERE table_schema = 'public' AND grantee = :r"
                ),
                {"r": APP_RUNTIME_ROLE},
            ).fetchall()
            live_grants: dict[str, set[str]] = defaultdict(set)
            for tbl, priv in grant_rows:
                live_grants[tbl].add(priv.upper())

            # Column presence, nullability, and normalized data type parity
            db_cols: dict[str, dict[str, tuple[bool, str, str | None]]] = defaultdict(dict)
            for tbl, col, nullable, dtype, udt, col_default in conn.execute(
                text(
                    "SELECT table_name, column_name, is_nullable, data_type, udt_name, column_default "
                    "FROM information_schema.columns WHERE table_schema = 'public'"
                )
            ).fetchall():
                db_cols[tbl][col] = (nullable == "YES", _normalize_pg_type(dtype, udt), col_default)

            orm_only_cols = []
            db_only_cols = []
            null_mismatches = []
            type_mismatches = []
            for tname in sorted(orm_tables & app_tables):
                ocols = {c.name: c for c in Base.metadata.tables[tname].columns}
                dcols = db_cols[tname]
                for c in sorted(set(ocols) - set(dcols)):
                    orm_only_cols.append(f"{tname}.{c}")
                for c in sorted(set(dcols) - set(ocols)):
                    db_only_cols.append(f"{tname}.{c}")
                for c in sorted(set(ocols) & set(dcols)):
                    db_null, db_type, _ = dcols[c]
                    if bool(ocols[c].nullable) != bool(db_null):
                        null_mismatches.append(f"{tname}.{c}")
                    orm_type = _normalize_orm_type(ocols[c])
                    if orm_type != db_type:
                        type_mismatches.append(f"{tname}.{c}(orm={orm_type},db={db_type})")
    finally:
        engine.dispose()

    unforced_rls = [r[0] for r in rls_rows if r[1] and not r[2]]
    forced_rls = {r[0] for r in rls_rows if r[1] and r[2]}
    rls_missing_policy = sorted(forced_rls - rls_policy_tables)

    grant_mismatches = []
    for tname, spec in POLICY_BY_TABLE.items():
        expected_privs = {p.upper() for p in spec.granted_privileges}
        actual_privs = live_grants.get(tname, set())
        if actual_privs != expected_privs:
            grant_mismatches.append(f"{tname}(expected={sorted(expected_privs)},actual={sorted(actual_privs)})")
    if "alembic_version" in live_grants:
        grant_mismatches.append(f"alembic_version must have NO {APP_RUNTIME_ROLE} grants, found {sorted(live_grants['alembic_version'])}")

    missing_funcs = sorted(EXPECTED_PUBLIC_FUNCTIONS - funcs)

    errors = []
    if orm_tables != priv_tables:
        errors.append(f"ORM vs db_privileges mismatch: {sorted(orm_tables ^ priv_tables)}")
    if orm_tables != app_tables:
        errors.append(f"ORM vs DB table mismatch: orm-db={sorted(orm_tables - app_tables)}, db-orm={sorted(app_tables - orm_tables)}")
    if orm_only_cols or db_only_cols or null_mismatches or type_mismatches:
        errors.append(
            f"Column parity errors: orm_only={orm_only_cols[:5]}, db_only={db_only_cols[:5]}, "
            f"null={null_mismatches[:5]}, type={type_mismatches[:5]}"
        )
    if unforced_rls:
        errors.append(f"Unforced RLS tables detected: {unforced_rls}")
    if rls_missing_policy:
        errors.append(f"RLS-enabled tables missing pg_policies entry: {rls_missing_policy}")
    if missing_funcs:
        errors.append(f"Missing expected PL/pgSQL functions: {missing_funcs}")
    if len(trigs) < 16:
        errors.append(f"Expected >= 16 triggers, found {len(trigs)}")
    if grant_mismatches:
        errors.append(f"scc_app grant mismatches ({len(grant_mismatches)}): {grant_mismatches[:5]}")
    if "correlation_links" not in app_tables:
        errors.append("CRITICAL: public.correlation_links is missing!")
    if revs != [EXPECTED_BASELINE_REVISION]:
        errors.append(f"Unexpected alembic_version: {revs} (expected ['{EXPECTED_BASELINE_REVISION}'])")

    return {
        "db_name": db_name,
        "pg_version": pg_version,
        "alembic_version": revs,
        "app_tables": len(app_tables),
        "rls_forced": len(forced_rls),
        "rls_unforced": len(unforced_rls),
        "rls_policy_tables": len(rls_policy_tables),
        "foreign_keys": fk_count,
        "unique_constraints": unique_count,
        "check_constraints": check_count,
        "indexes": index_count,
        "functions": len(funcs),
        "triggers": len(trigs),
        "grant_mismatches": len(grant_mismatches),
        "correlation_links_present": "correlation_links" in app_tables,
        "errors": errors,
    }


def _find_pg_bin(exe_name: str) -> str:
    found = shutil.which(exe_name)
    if found:
        return found
    pg_root = Path(r"C:\Program Files\PostgreSQL")
    if pg_root.exists():
        matches = sorted(pg_root.glob(f"*/bin/{exe_name}"), reverse=True)
        if matches:
            return str(matches[0])
    raise RuntimeError(f"Required PostgreSQL binary '{exe_name}' not found on PATH or in C:\\Program Files\\PostgreSQL.")


def _backup_dev_db_before_reset(admin_url: str, db_name: str) -> Path:
    parsed = urlparse(admin_url.replace("postgresql+psycopg://", "postgresql://"))
    backups_dir = BACKEND_DIR / "backups"
    backups_dir.mkdir(parents=True, exist_ok=True)
    ts = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d_%H%M%S")
    bk_path = backups_dir / f"{db_name}_pre_reset_{ts}.dump"
    env = {**os.environ, "PGPASSWORD": parsed.password or ""}

    pg_dump = _find_pg_bin("pg_dump.exe" if os.name == "nt" else "pg_dump")
    pg_restore = _find_pg_bin("pg_restore.exe" if os.name == "nt" else "pg_restore")

    r_dump = subprocess.run(
        [
            pg_dump,
            "-h", parsed.hostname or "127.0.0.1",
            "-p", str(parsed.port or 5432),
            "-U", parsed.username or "postgres",
            "-Fc", "-f", str(bk_path),
            db_name,
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if r_dump.returncode != 0:
        raise RuntimeError(f"Pre-reset pg_dump failed: {r_dump.stderr}")

    r_verify = subprocess.run([pg_restore, "--list", str(bk_path)], capture_output=True, text=True, check=False)
    if r_verify.returncode != 0 or len(r_verify.stdout.splitlines()) < 10:
        raise RuntimeError(f"Pre-reset backup verification failed: {r_verify.stderr}")
    print(f"PRE-RESET BACKUP VERIFIED: {bk_path} ({len(r_verify.stdout.splitlines())} TOC lines)")
    return bk_path


def _is_reset_allowed(db_name: str, allow_dev_reset: bool) -> bool:
    if db_name == "supplier_contract_control_test" or db_name.startswith("scc_disp_"):
        return True
    if db_name == "supplier_contract_control" and allow_dev_reset:
        return True
    return False


def reset_and_apply_baseline(admin_url: str, db_name: str, allow_dev_reset: bool, seed: bool) -> None:
    if not _is_reset_allowed(db_name, allow_dev_reset):
        raise SystemExit(
            f"REFUSED: Database '{db_name}' is not on the disposable/test reset allowlist "
            "('supplier_contract_control_test' or 'scc_disp_*'). To reset 'supplier_contract_control', "
            "pass --reset --confirm-reset --allow-dev-reset (triggers automatic verified pg_dump backup first)."
        )

    if db_name == "supplier_contract_control":
        _backup_dev_db_before_reset(admin_url, db_name)

    engine = sa.create_engine(admin_url)
    try:
        with engine.begin() as conn:
            conn.execute(text("DROP SCHEMA public CASCADE"))
            conn.execute(text("CREATE SCHEMA public"))
            conn.execute(text("REVOKE CREATE ON SCHEMA public FROM PUBLIC"))
            if db_name == "supplier_contract_control_test":
                role_exists = conn.execute(
                    text("SELECT 1 FROM pg_roles WHERE rolname = 'scc_test_migrator'")
                ).scalar()
                if role_exists:
                    conn.execute(text("ALTER SCHEMA public OWNER TO scc_test_migrator"))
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
        from sqlalchemy.orm import sessionmaker
        from app.core.database import create_db_engine
        from app.seed import seed_database

        s_eng = create_db_engine(admin_url)
        SessionLocal = sessionmaker(bind=s_eng)
        try:
            with SessionLocal() as session:
                seed_database(session)
        finally:
            s_eng.dispose()

    summary = verify_schema_parity(admin_url)
    print(
        f"VERIFIED {summary['db_name']} (PG {summary['pg_version']}): rev={summary['alembic_version']} "
        f"tables={summary['app_tables']} rls_forced={summary['rls_forced']} "
        f"fks={summary['foreign_keys']} uq={summary['unique_constraints']} chk={summary['check_constraints']} "
        f"idx={summary['indexes']} funcs={summary['functions']} trgs={summary['triggers']} "
        f"grant_mismatches={summary['grant_mismatches']} correlation_links={summary['correlation_links_present']}"
    )
    if summary["errors"]:
        for err in summary["errors"]:
            print("PARITY ERROR:", err)
        raise SystemExit(1)


def _resolve_admin_url(args: argparse.Namespace) -> tuple[str, str]:
    env_url = os.environ.get("DATABASE_ADMIN_URL")
    if env_url and not args.db:
        parsed = urlparse(env_url.replace("postgresql+psycopg://", "postgresql://"))
        return env_url, (parsed.path or "").lstrip("/")
    db_name = args.db or "supplier_contract_control"
    if env_url:
        parsed = urlparse(env_url.replace("postgresql+psycopg://", "postgresql://"))
        base = env_url.rsplit("/", 1)[0]
        return f"{base}/{db_name}", db_name
    return f"postgresql+psycopg://{args.user}:{args.password}@{args.host}:{args.port}/{db_name}", db_name


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Verify SCC single V4 baseline schema parity (default read-only) or perform guarded local reset."
    )
    parser.add_argument("--db", default=None, help="Target database name (defaults to DATABASE_ADMIN_URL db or supplier_contract_control)")
    parser.add_argument("--host", default=os.environ.get("PGHOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PGPORT", "5432")))
    parser.add_argument("--user", default=os.environ.get("PGUSER", "postgres"))
    parser.add_argument("--password", default=os.environ.get("PGPASSWORD", "postgres"))
    parser.add_argument("--reset", action="store_true", help="Request destructive schema reset (requires --confirm-reset)")
    parser.add_argument("--confirm-reset", action="store_true", help="Explicit confirmation required for --reset")
    parser.add_argument("--allow-dev-reset", action="store_true", help="Required when resetting supplier_contract_control (auto-backs up first)")
    parser.add_argument("--seed", action="store_true", help="Run app.seed.seed_database() after --reset")
    parser.add_argument("--verify-only", action="store_true", help="Read-only parity check (default when --reset is not passed)")
    args = parser.parse_args()

    admin_url, db_name = _resolve_admin_url(args)
    if not args.reset:
        summary = verify_schema_parity(admin_url)
        print(summary)
        if summary["errors"]:
            raise SystemExit(1)
        return

    if not args.confirm_reset:
        raise SystemExit("REFUSED: --reset requires explicit --confirm-reset flag.")

    reset_and_apply_baseline(admin_url, db_name, args.allow_dev_reset, args.seed)


if __name__ == "__main__":
    main()
