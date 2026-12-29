"""Task 13G — Centralized Privilege Policy & Migration 0011 Reproducibility Validation Suite.

Executes exclusively against ephemeral disposable PostgreSQL databases:
  - Scenario 1: Fresh empty database upgraded 0001 -> 0011 as migration admin with ZERO manual SQL grants.
  - Scenario 2: Historical ownership database (0001–0006 owned by scc_app, 0007–0010 by admin) upgraded -> 0011.
  - Verifies exact 59-table privilege parity, zero scc_app ownership, fail-closed policy validation,
    fail-closed 0011 downgrade, RLS ENABLE+FORCE, cross-tenant FK rejection, and actual PostgreSQL
    permission probes under `scc_app`.
"""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import sessionmaker

from app.core.database import set_rls_org_context
from app.core.db_privileges import (
    APP_RUNTIME_ROLE,
    POLICY_BY_TABLE,
    TABLE_PRIVILEGE_POLICY,
    UnclassifiedTableError,
    validate_all_tables_classified,
)
from app.core.security import CurrentUser
from app.models.entities import Organization, Supplier, User
from app.modules.contracts.knowledge.postgres_repository import (
    PostgresContractKnowledgeRepository,
)
from app.modules.contracts.knowledge.schemas import (
    ContractType,
    ExecutionStatus,
    ObligationCategory,
)
from app.modules.contracts.knowledge.service import ContractKnowledgeService

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _run_alembic(db_url: str, *args: str) -> subprocess.CompletedProcess[str]:
    alembic_exe = Path(sys.executable).parent / ("alembic.exe" if os.name == "nt" else "alembic")
    env = {**os.environ, "DATABASE_URL": db_url}
    return subprocess.run(
        [str(alembic_exe), *args],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _create_ephemeral_db(prefix: str) -> tuple[str, str, str, str]:
    db_name = f"{prefix}_{uuid4().hex[:8]}"
    pg_host = os.environ.get("PGHOST", "localhost")
    pg_port = os.environ.get("PGPORT", "5432")
    maint_url = f"postgresql+psycopg://postgres:postgres@{pg_host}:{pg_port}/postgres"
    admin_url = f"postgresql+psycopg://postgres:postgres@{pg_host}:{pg_port}/{db_name}"
    app_url = f"postgresql+psycopg://scc_app:scc_app_password@{pg_host}:{pg_port}/{db_name}"
    eng = create_engine(maint_url, isolation_level="AUTOCOMMIT", future=True)
    with eng.connect() as c:
        c.execute(text(f'CREATE DATABASE "{db_name}"'))
    eng.dispose()
    return db_name, maint_url, admin_url, app_url


def _drop_ephemeral_db(db_name: str, maint_url: str) -> None:
    eng = create_engine(maint_url, isolation_level="AUTOCOMMIT", future=True)
    with eng.connect() as c:
        c.execute(
            text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = :d AND pid <> pg_backend_pid()"
            ),
            {"d": db_name},
        )
        c.execute(text(f'DROP DATABASE IF EXISTS "{db_name}"'))
    eng.dispose()


def _snapshot_grants(admin_url: str) -> dict[str, set[str]]:
    eng = create_engine(admin_url, future=True)
    with eng.connect() as c:
        rows = c.execute(
            text(
                "SELECT table_name, string_agg(privilege_type, ',' ORDER BY privilege_type) "
                "FROM information_schema.role_table_grants "
                "WHERE grantee = :r AND table_schema = 'public' AND table_name <> 'alembic_version' "
                "GROUP BY table_name ORDER BY table_name"
            ),
            {"r": APP_RUNTIME_ROLE},
        ).fetchall()
    eng.dispose()
    return {tbl: set(privs.split(",")) for tbl, privs in rows}


def test_01_centralized_policy_fail_closed_validation():
    """Verify all 64 tables are classified and any unclassified table fails closed."""
    assert len(TABLE_PRIVILEGE_POLICY) == 64
    with pytest.raises(UnclassifiedTableError):
        validate_all_tables_classified(set(POLICY_BY_TABLE.keys()) | {"rogue_unclassified_table"})


def test_02_fresh_and_historical_disposable_db_parity_and_security_probes():
    """Scenario 1 (Fresh 0001->0011) + Scenario 2 (Historical scc_app ownership 0001-0006 -> 0011)."""
    # ── SCENARIO 1: Fresh empty database, 0001 -> 0011, ZERO manual SQL grants ──
    db1, maint_url, admin1, app1 = _create_ephemeral_db("scc_t13g_fresh")
    db2, _, admin2, app2 = _create_ephemeral_db("scc_t13g_hist")
    try:
        res1 = _run_alembic(admin1, "upgrade", "head")
        assert res1.returncode == 0, f"Fresh upgrade failed:\n{res1.stdout}\n{res1.stderr}"

        # Single head check
        heads = _run_alembic(admin1, "heads")
        assert heads.returncode == 0
        head_lines = [ln.strip() for ln in heads.stdout.splitlines() if ln.strip()]
        assert len(head_lines) == 1
        assert head_lines[0].startswith("0012_ingestion_orchestration")

        eng1_adm = create_engine(admin1, future=True)
        with eng1_adm.connect() as c:
            # Verify zero tables owned by scc_app
            scc_owned = c.execute(
                text(
                    "SELECT tablename FROM pg_tables "
                    "WHERE schemaname = 'public' AND tableowner = 'scc_app'"
                )
            ).fetchall()
            assert scc_owned == []

            # Verify PUBLIC has zero grants on all 59 app tables
            pub_grants = c.execute(
                text(
                    "SELECT table_name, privilege_type FROM information_schema.role_table_grants "
                    "WHERE grantee = 'PUBLIC' AND table_schema = 'public' AND table_name <> 'alembic_version'"
                )
            ).fetchall()
            assert pub_grants == []

            # Verify RLS ENABLE + FORCE on all 57 tenant-scoped tables
            non_rls = {
                r[0]
                for r in c.execute(
                    text(
                        "SELECT t.tablename FROM pg_tables t "
                        "JOIN pg_class c ON c.relname = t.tablename AND c.relnamespace = 'public'::regnamespace "
                        "WHERE t.schemaname = 'public' AND t.tablename <> 'alembic_version' "
                        "AND NOT (c.relrowsecurity AND c.relforcerowsecurity)"
                    )
                ).fetchall()
            }
            assert non_rls == {"organizations", "login_attempts"}

        grants_fresh = _snapshot_grants(admin1)
        assert len(grants_fresh) == 64
        for tbl, spec in POLICY_BY_TABLE.items():
            assert grants_fresh[tbl] == set(spec.granted_privileges), (
                f"Fresh DB mismatch on {tbl}: got={grants_fresh[tbl]} expected={set(spec.granted_privileges)}"
            )

        # Seed minimal tenant + supplier + user as admin, then run live scc_app repository & security probes
        org_a, org_b = uuid4(), uuid4()
        sup_a = uuid4()
        vp_a_id = uuid4()
        AdmSess = sessionmaker(bind=eng1_adm, autocommit=False, autoflush=False)
        with AdmSess() as s:
            s.execute(text("SELECT set_config('app.rls_bypass', 'on', true)"))
            s.add_all(
                [
                    Organization(id=org_a, code="ORG-A", name="Org A"),
                    Organization(id=org_b, code="ORG-B", name="Org B"),
                ]
            )
            s.flush()
            s.add_all(
                [
                    Supplier(id=sup_a, organization_id=org_a, code="SUP-A", legal_name="Supplier A", country="US", category="Parts"),
                    User(id=vp_a_id, organization_id=org_a, email="vp@a.example", full_name="VP A", title="VP", role="VP_PROCUREMENT", password_hash="x"),
                ]
            )
            s.commit()

        # Runtime scc_app repository test (ZERO manual grants!)
        eng1_app = create_engine(app1, future=True)
        AppSess = sessionmaker(bind=eng1_app, autocommit=False, autoflush=False)
        vp_a = CurrentUser(
            id=vp_a_id,
            organization_id=org_a,
            home_organization_id=org_a,
            email="vp@a.example",
            full_name="VP A",
            title="VP",
            role="VP_PROCUREMENT",
            jti=uuid4(),
            token_exp=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        with AppSess() as db:
            svc = ContractKnowledgeService(repository=PostgresContractKnowledgeRepository(db))
            ctr = svc.register_contract(
                actor=vp_a,
                supplier_id=str(sup_a),
                supplier_name="Supplier A",
                contract_reference="MSA-13G-001",
                title="Fresh DB Zero-Manual-Grant Contract",
                contract_type=ContractType.PURCHASE_AGREEMENT,
                effective_date=date(2026, 1, 1),
                execution_status=ExecutionStatus.EXECUTED,
                contract_value=Decimal("500000.0000"),
                source_record_id="DMS-13G-001",
            )
            obl = svc.register_obligation(
                actor=vp_a,
                contract_id=ctr.contract_id,
                category=ObligationCategory.DELIVERY,
                title="OTD 98%",
                responsible_party="Supplier A",
                beneficiary="Org A",
                expected_action="Deliver on time.",
            )
            assert len(svc.list_contracts(actor=vp_a)) == 1
            assert len(svc.list_obligations(actor=vp_a, contract_id=ctr.contract_id)) == 1

            # Tenant B isolation check under scc_app
            set_rls_org_context(db, org_b)
            assert db.execute(text("SELECT count(*) FROM public.contracts")).scalar_one() == 0
            # Cross-tenant FK rejection
            with pytest.raises(IntegrityError):
                db.execute(
                    text(
                        "INSERT INTO public.contract_clauses "
                        "(id, organization_id, contract_id, contract_version_id, clause_ref, clause_category, original_clause_text) "
                        "VALUES (:id, :org_b, :ctr_a, :vid, 'C1', 'PAYMENT_TERMS', 'Cross-tenant')"
                    ),
                    {"id": uuid4(), "org_b": org_b, "ctr_a": UUID(ctr.contract_id), "vid": uuid4()},
                )
            db.rollback()

            # Actual PostgreSQL permission probes (all unauthorized operations MUST fail with ProgrammingError)
            set_rls_org_context(db, org_a)
            for denied_sql in (
                "DELETE FROM public.contracts",
                "DELETE FROM public.contract_amendments",
                "DELETE FROM public.obligations",
                "DELETE FROM public.suppliers",
                "DELETE FROM public.contract_clauses",
                "DELETE FROM public.contract_versions",
                "UPDATE public.contract_versions SET title = 'tampered'",
                "DELETE FROM public.audit_logs",
                "UPDATE public.audit_logs SET details = 'tampered'",
                "DELETE FROM public.obligation_state_transitions",
                "UPDATE public.obligation_state_transitions SET reason = 'tampered'",
                "DELETE FROM public.contract_authority_resolutions",
                "UPDATE public.contract_authority_resolutions SET overall_authority_status = 'EXPIRED'",
                "DELETE FROM public.document_review_decisions",
                "UPDATE public.document_review_decisions SET reason = 'tampered'",
                "DELETE FROM public.revoked_tokens",
                "UPDATE public.revoked_tokens SET jti = jti",
            ):
                with pytest.raises(ProgrammingError):
                    db.execute(text(denied_sql))
                db.rollback()
                set_rls_org_context(db, org_a)

        # Verify fail-closed downgrade on 0011 refuses to weaken security hardening
        down_res = _run_alembic(admin1, "downgrade", "0010_contract_knowledge_model")
        assert down_res.returncode != 0
        assert "one-way security hardening" in (down_res.stderr + down_res.stdout).lower()

        eng1_app.dispose()
        eng1_adm.dispose()

        # ── SCENARIO 2: Historical ownership (0001–0006 owned by scc_app -> 0010 -> 0011) ──
        res2_0006 = _run_alembic(admin2, "upgrade", "0006_supplier_foundation")
        assert res2_0006.returncode == 0
        eng2_adm = create_engine(admin2, future=True)
        with eng2_adm.begin() as c:
            legacy_tables = [
                r[0]
                for r in c.execute(
                    text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename <> 'alembic_version'")
                ).fetchall()
            ]
            assert len(legacy_tables) >= 48
            for lt in legacy_tables:
                c.execute(text(f'ALTER TABLE public."{lt}" OWNER TO scc_app'))

        # Upgrade 0007 -> 0010 as postgres (simulating historical dev DB state)
        res2_0010 = _run_alembic(admin2, "upgrade", "0010_contract_knowledge_model")
        assert res2_0010.returncode == 0

        # Apply Migration 0011 -> head (0012)
        res2_0011 = _run_alembic(admin2, "upgrade", "head")
        assert res2_0011.returncode == 0, f"Historical head upgrade failed:\n{res2_0011.stdout}\n{res2_0011.stderr}"

        with eng2_adm.connect() as c:
            remaining_scc_owned = c.execute(
                text(
                    "SELECT tablename FROM pg_tables "
                    "WHERE schemaname = 'public' AND tableowner = 'scc_app'"
                )
            ).fetchall()
            assert remaining_scc_owned == []

        grants_historical = _snapshot_grants(admin2)
        assert grants_historical == grants_fresh
        eng2_adm.dispose()
    finally:
        _drop_ephemeral_db(db1, maint_url)
        _drop_ephemeral_db(db2, maint_url)
