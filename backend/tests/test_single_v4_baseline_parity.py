"""Automated comprehensive verification of the single consolidated SCC V4 baseline (0001_v4_baseline).

Creates an ephemeral disposable PostgreSQL database, applies `alembic upgrade head`
(the single 0001_v4_baseline.py), verifies comprehensive ORM/DB/privilege/constraint/index/
RLS/policy/function/trigger/grant parity, verifies scc_app fail-closed RLS and reference seeds,
verifies downgrade safety guard, and drops the DB cleanly.
"""

from __future__ import annotations

import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
import sqlalchemy as sa
from sqlalchemy import text

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from scripts.reset_dev_db import verify_schema_parity  # noqa: E402


def test_single_v4_baseline_fresh_disposable_postgres() -> None:
    alembic_exe = Path(sys.executable).parent / ("alembic.exe" if os.name == "nt" else "alembic")
    r_heads = subprocess.run(
        [str(alembic_exe), "heads"],
        cwd=str(BACKEND_DIR),
        capture_output=True,
        text=True,
        check=False,
    )
    assert r_heads.returncode == 0, r_heads.stderr
    assert r_heads.stdout.strip() == "0001_v4_baseline (head)", f"Expected single head 0001_v4_baseline, got: {r_heads.stdout}"

    # Verify only 1 active migration file exists in backend/alembic/versions/
    version_files = [
        f.name for f in (BACKEND_DIR / "alembic" / "versions").glob("*.py")
        if not f.name.startswith("__")
    ]
    assert version_files == ["0001_v4_baseline.py"], f"Expected single baseline file, found: {version_files}"

    # Verify PostgreSQL 16 compatibility: no PG17/18-only SET transaction_timeout or psql \restrict meta-commands
    for sql_file in ("v4_baseline_schema.sql", "v4_baseline_ref_seeds.sql"):
        sql_text = (BACKEND_DIR / "alembic" / "baseline" / sql_file).read_text(encoding="utf-8")
        assert "transaction_timeout" not in sql_text, f"{sql_file} contains PG17/18-only transaction_timeout"
        assert "\\restrict" not in sql_text and "\\unrestrict" not in sql_text, f"{sql_file} contains psql meta-command"

    db_name = f"scc_disp_v4_base_{uuid.uuid4().hex[:8]}"
    host = os.environ.get("PGHOST", "127.0.0.1")
    port = os.environ.get("PGPORT", "5432")
    pg_pass = os.environ.get("PGPASSWORD", "postgres")
    adm = sa.create_engine(
        f"postgresql+psycopg://postgres:{pg_pass}@{host}:{port}/postgres",
        isolation_level="AUTOCOMMIT",
    )
    with adm.connect() as conn:
        conn.execute(text(f"CREATE DATABASE {db_name} OWNER postgres"))

    try:
        admin_url = f"postgresql+psycopg://postgres:{pg_pass}@{host}:{port}/{db_name}"
        # Guard check: --reset without --confirm-reset must be refused
        r_refuse = subprocess.run(
            [sys.executable, str(BACKEND_DIR / "scripts" / "reset_dev_db.py"), "--db", db_name, "--reset"],
            cwd=str(BACKEND_DIR),
            capture_output=True,
            text=True,
            check=False,
        )
        assert r_refuse.returncode != 0, "Expected --reset without --confirm-reset to be refused"

        # Apply single baseline via explicit --reset --confirm-reset
        r_apply = subprocess.run(
            [
                sys.executable,
                str(BACKEND_DIR / "scripts" / "reset_dev_db.py"),
                "--db", db_name,
                "--reset",
                "--confirm-reset",
            ],
            cwd=str(BACKEND_DIR),
            env={**os.environ, "DATABASE_ADMIN_URL": admin_url},
            capture_output=True,
            text=True,
            check=False,
        )
        assert r_apply.returncode == 0, f"reset_dev_db failed:\nSTDOUT:\n{r_apply.stdout}\nSTDERR:\n{r_apply.stderr}"

        # Comprehensive catalog parity assertions
        summary = verify_schema_parity(admin_url)
        assert summary["errors"] == [], f"Schema parity errors: {summary['errors']}"
        assert summary["alembic_version"] == ["0001_v4_baseline"]
        assert summary["app_tables"] == 247
        assert summary["rls_forced"] == 240
        assert summary["rls_unforced"] == 0
        assert summary["rls_policy_tables"] == 240
        assert summary["foreign_keys"] >= 580
        assert summary["unique_constraints"] >= 300
        assert summary["check_constraints"] > 0
        assert summary["indexes"] >= 400
        assert summary["functions"] == 17
        assert summary["triggers"] >= 34
        assert summary["grant_mismatches"] == 0
        assert summary["correlation_links_present"] is True

        # Verify downgrade guard refuses accidental downgrade without SCC_ALLOW_BASELINE_DOWNGRADE=1
        r_down_blocked = subprocess.run(
            [str(alembic_exe), "downgrade", "base"],
            cwd=str(BACKEND_DIR),
            env={**os.environ, "DATABASE_URL": admin_url, "SCC_ALLOW_BASELINE_DOWNGRADE": "0"},
            capture_output=True,
            text=True,
            check=False,
        )
        assert r_down_blocked.returncode != 0, "Expected guarded baseline downgrade to fail without opt-in env var"

        # Verify least-privilege runtime role (scc_app) behavior & reference seeds
        app_eng = sa.create_engine(f"postgresql+psycopg://scc_app:scc_app_password@{host}:{port}/{db_name}")
        try:
            with app_eng.connect() as conn:
                ref_currencies = conn.execute(text("SELECT count(*) FROM public.v4_ref_currencies")).scalar_one()
                assert ref_currencies > 0, "Expected v4_ref_currencies to be seeded by baseline"
                tenants_no_ctx = conn.execute(text("SELECT count(*) FROM public.v4_tenants")).scalar_one()
                assert tenants_no_ctx == 0, "RLS must fail closed when app.current_org_id is unset"
                with pytest.raises(sa.exc.ProgrammingError):
                    conn.execute(text("SELECT version_num FROM public.alembic_version")).fetchall()
        finally:
            app_eng.dispose()
    finally:
        with adm.connect() as conn:
            conn.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :db AND pid != pg_backend_pid()"
                ),
                {"db": db_name},
            )
            conn.execute(text(f"DROP DATABASE IF EXISTS {db_name}"))
        adm.dispose()
