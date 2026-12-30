"""Single consolidated SCC V4 canonical database baseline.

Revision ID: 0001_v4_baseline
Revises: None
Create Date: 2026-12-30

Replaces the historical 18-file migration chain (0001..0018, preserved in Git history)
with one authoritative, deterministic V4 schema baseline containing:
  - All 117 canonical application tables (including permanently preserved correlation_links & audit_logs)
  - All 468 foreign keys, unique/check constraints, and indexes
  - All 17 PL/pgSQL lifecycle & append-only immutability functions and 16 triggers
  - All 110 forced PostgreSQL RLS policies (0 unforced)
  - Centralized scc_app least-privilege grants via app.core.db_privileges
  - Idempotent V4 ISO reference seed data (countries, currencies, incoterms, languages, UOMs)
"""

from __future__ import annotations

from pathlib import Path
from typing import Sequence, Union

from alembic import op
from sqlalchemy import text

from app.core.db_privileges import APP_RUNTIME_ROLE, validate_all_tables_classified

revision: str = "0001_v4_baseline"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

BASELINE_DIR = Path(__file__).resolve().parent.parent / "baseline"
SCHEMA_SQL_PATH = BASELINE_DIR / "v4_baseline_schema.sql"
REF_SEEDS_SQL_PATH = BASELINE_DIR / "v4_baseline_ref_seeds.sql"


def _apply_least_privilege_grants() -> None:
    """Apply centralized scc_app least-privilege policy across all 117 application tables."""
    conn = op.get_bind()
    conn.execute(text("REVOKE CREATE ON SCHEMA public FROM PUBLIC"))
    role_exists = conn.execute(
        text("SELECT 1 FROM pg_roles WHERE rolname = :r"),
        {"r": APP_RUNTIME_ROLE},
    ).scalar()
    if not role_exists:
        return

    conn.execute(text(f"REVOKE CREATE ON SCHEMA public FROM {APP_RUNTIME_ROLE}"))
    conn.execute(text(f"GRANT USAGE ON SCHEMA public TO {APP_RUNTIME_ROLE}"))

    table_rows = conn.execute(
        text(
            "SELECT tablename FROM pg_tables "
            "WHERE schemaname = 'public' AND tablename <> 'alembic_version'"
        )
    ).fetchall()
    specs = validate_all_tables_classified({row[0] for row in table_rows})
    for spec in specs:
        priv_sql = ", ".join(spec.granted_privileges)
        conn.execute(
            text(f'REVOKE ALL ON public."{spec.table_name}" FROM PUBLIC, {APP_RUNTIME_ROLE}')
        )
        conn.execute(
            text(f'GRANT {priv_sql} ON public."{spec.table_name}" TO {APP_RUNTIME_ROLE}')
        )

    # Grant sequence usage if any sequences exist in public
    seq_rows = conn.execute(
        text("SELECT sequencename FROM pg_sequences WHERE schemaname = 'public'")
    ).fetchall()
    for (seq_name,) in seq_rows:
        conn.execute(
            text(f'GRANT USAGE, SELECT ON SEQUENCE public."{seq_name}" TO {APP_RUNTIME_ROLE}')
        )

    # Ensure runtime role cannot tamper with alembic_version
    alembic_exists = conn.execute(
        text("SELECT 1 FROM pg_tables WHERE schemaname = 'public' AND tablename = 'alembic_version'")
    ).scalar()
    if alembic_exists:
        conn.execute(text(f"REVOKE ALL ON public.alembic_version FROM PUBLIC, {APP_RUNTIME_ROLE}"))


def upgrade() -> None:
    conn = op.get_bind()
    schema_sql = SCHEMA_SQL_PATH.read_text(encoding="utf-8")
    conn.exec_driver_sql(schema_sql.replace("%", "%%"))
    conn.execute(text("SET search_path TO public"))

    if REF_SEEDS_SQL_PATH.exists():
        seed_sql = REF_SEEDS_SQL_PATH.read_text(encoding="utf-8")
        if seed_sql.strip():
            conn.exec_driver_sql(seed_sql.replace("%", "%%"))
            conn.execute(text("SET search_path TO public"))

    _apply_least_privilege_grants()


def downgrade() -> None:
    """Drop all baseline objects in public schema (explicitly guarded for disposable/dev DBs only)."""
    import os

    if os.environ.get("SCC_ALLOW_BASELINE_DOWNGRADE") != "1":
        raise RuntimeError(
            "Refusing to run destructive baseline downgrade without SCC_ALLOW_BASELINE_DOWNGRADE=1. "
            "Persistent databases must use verified pg_dump -Fc backups for recovery."
        )
    conn = op.get_bind()
    conn.execute(text("DROP SCHEMA public CASCADE"))
    conn.execute(text("CREATE SCHEMA public"))
    conn.execute(text("REVOKE CREATE ON SCHEMA public FROM PUBLIC"))
