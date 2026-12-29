"""Migration 0011: Centralized `scc_app` Least-Privilege Parity & Ownership Separation.

Remedies Task 13F findings so that BOTH fresh databases (`0001` -> `0011`) and
historically upgraded databases (`0001`–`0006` legacy `scc_app` ownership -> `0011`)
converge to the exact same least-privilege PostgreSQL security configuration without
manual SQL fixes.

Revision ID: 0011_scc_app_least_privilege_parity
Revises: 0010_contract_knowledge_model
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

from app.core.db_privileges import (
    APP_RUNTIME_ROLE,
    SEQUENCE_PRIVILEGE_POLICY,
    validate_all_tables_classified,
)

revision = "0011_scc_app_privilege_parity"
down_revision = "0010_contract_knowledge_model"
branch_labels = None
depends_on = None


def _quote_ident(ident: str) -> str:
    return '"' + ident.replace('"', '""') + '"'


def upgrade() -> None:
    bind = op.get_bind()

    # 1. Verify migration administrator role (never hardcoded to 'postgres'; fail closed if scc_app)
    migrator_role = bind.execute(sa.text("SELECT current_user")).scalar_one()
    if migrator_role == APP_RUNTIME_ROLE:
        raise RuntimeError(
            "Migration 0011 must be executed by a migration administrator role, not 'scc_app'."
        )

    app_role_exists = bind.execute(
        sa.text("SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :r)"),
        {"r": APP_RUNTIME_ROLE},
    ).scalar_one()
    if not app_role_exists:
        raise RuntimeError(
            f"Application runtime role '{APP_RUNTIME_ROLE}' does not exist. "
            "Provision the runtime role before running Migration 0011."
        )

    # 2. Discover all public application tables and validate fail-closed against centralized policy
    rows = bind.execute(
        sa.text(
            "SELECT tablename, tableowner FROM pg_tables "
            "WHERE schemaname = 'public' ORDER BY tablename"
        )
    ).fetchall()
    db_tables = {r[0] for r in rows}
    table_owners = {r[0]: r[1] for r in rows}
    specs = validate_all_tables_classified(db_tables)

    migrator_q = _quote_ident(migrator_role)
    app_q = _quote_ident(APP_RUNTIME_ROLE)

    # 3. Schema-level least-privilege: USAGE only (no CREATE) for scc_app; revoke PUBLIC CREATE
    op.execute(f"REVOKE CREATE ON SCHEMA public FROM PUBLIC, {app_q}")
    op.execute(f"GRANT USAGE ON SCHEMA public TO {app_q}")
    op.execute(f"REVOKE ALL ON public.alembic_version FROM PUBLIC, {app_q}")
    op.execute(f"GRANT SELECT ON public.alembic_version TO {app_q}")

    # 4. Ownership remediation: transfer any scc_app-owned application tables to migrator role
    for spec in specs:
        tbl_q = _quote_ident(spec.table_name)
        if table_owners.get(spec.table_name) == APP_RUNTIME_ROLE:
            op.execute(f"ALTER TABLE public.{tbl_q} OWNER TO {migrator_q}")

    # Transfer any scc_app-owned sequences in public to migrator role
    seq_rows = bind.execute(
        sa.text(
            "SELECT sequencename, sequenceowner FROM pg_sequences "
            "WHERE schemaname = 'public' ORDER BY sequencename"
        )
    ).fetchall()
    for seq_name, seq_owner in seq_rows:
        seq_q = _quote_ident(seq_name)
        if seq_owner == APP_RUNTIME_ROLE:
            op.execute(f"ALTER SEQUENCE public.{seq_q} OWNER TO {migrator_q}")

    # 5. Privilege reconciliation: revoke PUBLIC & excess scc_app grants, then apply exact policy
    for spec in specs:
        tbl_q = _quote_ident(spec.table_name)
        priv_sql = ", ".join(spec.granted_privileges)
        op.execute(f"REVOKE ALL ON public.{tbl_q} FROM PUBLIC, {app_q}")
        op.execute(f"GRANT {priv_sql} ON public.{tbl_q} TO {app_q}")

    # Explicit sequence allowlist (fail closed: revoke all first, grant only allowlisted sequences)
    allowlisted_seqs = {s.sequence_name: s for s in SEQUENCE_PRIVILEGE_POLICY}
    for seq_name, _ in seq_rows:
        seq_q = _quote_ident(seq_name)
        op.execute(f"REVOKE ALL ON SEQUENCE public.{seq_q} FROM PUBLIC, {app_q}")
        if seq_name in allowlisted_seqs:
            seq_spec = allowlisted_seqs[seq_name]
            s_privs = [
                p
                for p, enabled in (("USAGE", seq_spec.allow_usage), ("SELECT", seq_spec.allow_select))
                if enabled
            ]
            if s_privs:
                op.execute(f"GRANT {', '.join(s_privs)} ON SEQUENCE public.{seq_q} TO {app_q}")

    # 6. Configure default privileges for future objects created by this migration administrator
    # Note: PostgreSQL ALTER DEFAULT PRIVILEGES is scoped to the creating role (migrator_role) and schema (public).
    op.execute(
        f"ALTER DEFAULT PRIVILEGES FOR ROLE {migrator_q} IN SCHEMA public "
        f"REVOKE ALL ON TABLES FROM PUBLIC, {app_q}"
    )
    op.execute(
        f"ALTER DEFAULT PRIVILEGES FOR ROLE {migrator_q} IN SCHEMA public "
        f"REVOKE ALL ON SEQUENCES FROM PUBLIC, {app_q}"
    )


def downgrade() -> None:
    """Fail-closed downgrade: intentionally refuses to weaken least-privilege security hardening.

    Restoring legacy `scc_app` table ownership or excessive `DELETE`/`UPDATE`/`TRUNCATE`
    privileges on governed and append-only tables would reintroduce critical security
    defects identified in Task 13F. To revert schema state, restore from a verified
    pre-migration backup instead.
    """
    raise RuntimeError(
        "Migration 0011_scc_app_least_privilege_parity is a one-way security hardening "
        "migration and cannot be downgraded automatically. Restore from a verified backup "
        "if rollback is required."
    )
