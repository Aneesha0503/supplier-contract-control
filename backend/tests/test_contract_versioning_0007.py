"""Task 2D.4.5C-R1 — Migration 0007, Core Models, Trigger, RLS & Conservative Backfill Tests.

Strictly runs against the isolated test database `supplier_contract_control_test`.
Covers all 20 Section 10 security/trigger/constraint checks + Section 11 migration,
data preservation, backfill provenance (`BASELINE_CAPTURED` vs `INFERRED_UNVERIFIED`),
financial precision, and round-trip (`0007 -> 0006 -> 0007`) acceptance criteria.
"""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import inspect as sa_inspect
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

import app.models  # noqa: F401
from app.core.database import Base, set_rls_bypass, set_rls_org_context
from app.models.canonical import IngestionEvent, SourceSystem
from app.models.entities import (
    AssuranceRun,
    Contract,
    ContractAmendment,
    ContractVersion,
    Document,
    LegalEntity,
    Obligation,
    Supplier,
    User,
)
from app.models.services import ServiceRateCard, ServiceSlaDefinition
from app.seed import ORG_A_ID, ORG_B_ID
from tests.conftest import TEST_DATABASE_URL, run_alembic_as_admin, sync_test_runtime_privileges


def _assert_sqlstate_55000(exc_info) -> None:
    err = exc_info.value
    orig = getattr(err, "orig", None)
    sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    if sqlstate is not None:
        assert sqlstate == "55000", f"Expected SQLSTATE 55000, got {sqlstate}: {err}"
    else:
        assert "55000" in str(err) or "immutable" in str(err).lower() or "rejected" in str(err).lower()


def _assert_denied_or_immutable(exc_info) -> None:
    err = exc_info.value
    orig = getattr(err, "orig", None)
    sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    if sqlstate is not None:
        assert sqlstate in ("42501", "55000"), f"Expected SQLSTATE 42501 or 55000, got {sqlstate}: {err}"
    else:
        msg = str(err).lower()
        assert "permission denied" in msg or "55000" in msg or "immutable" in msg or "rejected" in msg


def _make_source(db: Session, org_id, code: str) -> SourceSystem:
    src = SourceSystem(
        organization_id=org_id,
        system_code=code,
        name=f"CLM {code}",
        domain_type="CLM",
        vendor_type="CONGA",
        integration_mode="WEBHOOK",
        is_simulated=True,
    )
    db.add(src)
    db.flush()
    return src


# ── 1. MIGRATION INTEGRITY & METADATA PARITY ─────────────────────────────────


def test_01_migration_0007_schema_metadata_and_constraints(pg_engine, db_session: Session):
    assert "test" in TEST_DATABASE_URL.lower()
    insp = sa_inspect(pg_engine)

    with pg_engine.connect() as conn:
        rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        assert rev in ("0007_contract_versioning", "0008_cv_lifecycle_hardening")

        db_tables = {
            r[0]
            for r in conn.execute(
                text(
                    "SELECT tablename FROM pg_tables "
                    "WHERE schemaname = 'public' AND tablename <> 'alembic_version'"
                )
            ).fetchall()
        }
        assert len(db_tables) == 50
        assert db_tables == set(Base.metadata.tables.keys())
        assert "contract_amendments" in db_tables

        # Check all modified/added tables match ORM metadata columns 1:1
        for tbl in ("contracts", "contract_amendments", "contract_versions", "assurance_runs", "documents"):
            db_cols = {c["name"] for c in insp.get_columns(tbl)}
            orm_cols = {c.name for c in Base.metadata.tables[tbl].columns}
            assert db_cols == orm_cols, f"Drift on {tbl}: db-orm={db_cols - orm_cols}, orm-db={orm_cols - db_cols}"

        # Confirm fk_contract_versions_org_contract is RESTRICT (never CASCADE)
        del_type = conn.execute(
            text(
                "SELECT confdeltype FROM pg_constraint WHERE conname = 'fk_contract_versions_org_contract'"
            )
        ).scalar_one()
        assert del_type == "r", f"Expected RESTRICT ('r'), got {del_type}"

        # Confirm column-specific ON DELETE SET NULL (ingested_event_id) preserves organization_id
        for fk_name in ("fk_amd_org_ing_evt", "fk_cv_org_ing_evt"):
            fk_def = conn.execute(
                text("SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = :n"),
                {"n": fk_name},
            ).scalar_one()
            assert "ON DELETE SET NULL (ingested_event_id)" in fk_def

        # Confirm NUMERIC(18,4) precision preserved on commercial_delta & snapshot
        num_rows = conn.execute(
            text(
                "SELECT table_name, column_name, numeric_precision, numeric_scale "
                "FROM information_schema.columns "
                "WHERE table_name IN ('contract_amendments', 'contract_versions') "
                "AND column_name IN ('commercial_delta', 'total_contract_value_snapshot')"
            )
        ).fetchall()
        assert len(num_rows) == 3
        for tbl, col, prec, scale in num_rows:
            assert (prec, scale) == (18, 4), f"{tbl}.{col} precision={(prec, scale)}"

        # Confirm trigger & function exist
        assert (
            conn.execute(
                text("SELECT count(*) FROM pg_trigger WHERE tgname = 'trg_contract_versions_immutable'")
            ).scalar_one()
            == 1
        )
        assert (
            conn.execute(
                text("SELECT count(*) FROM pg_proc WHERE proname = 'prevent_contract_version_mutation'")
            ).scalar_one()
            == 1
        )


# ── 2. RLS & FORCE RLS + CROSS-TENANT COMPOSITE FK ISOLATION (ITEMS 1–8) ────


def test_02_contract_amendments_rls_and_cross_tenant_isolation(db_session: Session):
    # Items 1 & 2: RLS ENABLED + FORCED + policy present
    rls_info = db_session.execute(
        text(
            "SELECT c.relrowsecurity, c.relforcerowsecurity "
            "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "WHERE n.nspname = 'public' AND c.relname = 'contract_amendments'"
        )
    ).one()
    assert tuple(rls_info) == (True, True)

    policy_count = db_session.execute(
        text(
            "SELECT count(*) FROM pg_policies "
            "WHERE schemaname = 'public' AND tablename = 'contract_amendments' "
            "AND policyname = 'tenant_isolation_contract_amendments'"
        )
    ).scalar_one()
    assert policy_count == 1

    # Seed one amendment in Org B using direct SQL under Org B RLS
    set_rls_org_context(db_session, ORG_B_ID)
    ctr_b = db_session.execute(
        select(Contract).where(Contract.organization_id == ORG_B_ID)
    ).scalars().first()
    assert ctr_b is not None
    amd_b_id = uuid4()
    db_session.execute(
        text(
            "INSERT INTO contract_amendments "
            "(id, organization_id, contract_id, amendment_code, proposed_version_number, "
            "amendment_kind, amendment_state, title, effective_from, currency, origin_type) "
            "VALUES (:id, :org, :ctr, 'AMD-B-RLS', 'v2.0', 'AMENDMENT', 'RECEIVED', "
            "'Tenant B Proposal', '2026-08-01', 'USD', 'INTEGRATION')"
        ),
        {"id": amd_b_id, "org": ORG_B_ID, "ctr": ctr_b.id},
    )
    db_session.flush()

    # Item 3: Tenant A cannot read, update, delete, or insert Tenant B rows under RLS
    set_rls_org_context(db_session, ORG_A_ID)
    visible_a = db_session.execute(
        text("SELECT count(*) FROM contract_amendments WHERE id = :id"), {"id": amd_b_id}
    ).scalar_one()
    assert visible_a == 0

    upd_count = db_session.execute(
        text("UPDATE contract_amendments SET title = 'Tampered' WHERE id = :id"), {"id": amd_b_id}
    ).rowcount
    assert upd_count == 0

    del_count = db_session.execute(
        text("DELETE FROM contract_amendments WHERE id = :id"), {"id": amd_b_id}
    ).rowcount
    assert del_count == 0

    with pytest.raises(DBAPIError):
        db_session.execute(
            text(
                "INSERT INTO contract_amendments "
                "(id, organization_id, contract_id, amendment_code, proposed_version_number, "
                "title, effective_from) "
                "VALUES (:id, :org_b, :ctr_b, 'AMD-B-INJ', 'v2.0', 'Cross tenant write', '2026-09-01')"
            ),
            {"id": uuid4(), "org_b": ORG_B_ID, "ctr_b": ctr_b.id},
        )
    db_session.rollback()


def test_03_cross_tenant_composite_fks_and_current_version_contract_match(db_session: Session):
    set_rls_bypass(db_session, True)
    ctr_a1, ctr_a2 = (
        db_session.execute(select(Contract).where(Contract.organization_id == ORG_A_ID).order_by(Contract.contract_number))
        .scalars()
        .all()[:2]
    )
    ver_a1 = (
        db_session.execute(
            select(ContractVersion).where(
                ContractVersion.organization_id == ORG_A_ID,
                ContractVersion.contract_id == ctr_a1.id,
            )
        )
        .scalars()
        .first()
    )
    ver_a2 = (
        db_session.execute(
            select(ContractVersion).where(
                ContractVersion.organization_id == ORG_A_ID,
                ContractVersion.contract_id == ctr_a2.id,
            )
        )
        .scalars()
        .first()
    )
    ctr_b = db_session.execute(select(Contract).where(Contract.organization_id == ORG_B_ID)).scalars().first()
    if ver_a2 is None:
        ver_a2 = ContractVersion(
            organization_id=ORG_A_ID,
            contract_id=ctr_a2.id,
            sequence_number=1,
            version_number="v1.0",
            amendment_code="BASE",
            version_status="EFFECTIVE",
            is_current=True,
            title="Baseline v1.0 for ctr_a2",
            effective_from=date(2026, 1, 1),
        )
        db_session.add(ver_a2)
        db_session.flush()
    ver_b = (
        db_session.execute(
            select(ContractVersion).where(
                ContractVersion.organization_id == ORG_B_ID,
                ContractVersion.contract_id == ctr_b.id,
            )
        )
        .scalars()
        .first()
    )
    if ver_b is None:
        ver_b = ContractVersion(
            organization_id=ORG_B_ID,
            contract_id=ctr_b.id,
            sequence_number=1,
            version_number="v1.0",
            amendment_code="BASE",
            version_status="EFFECTIVE",
            is_current=True,
            title="Baseline v1.0 for ctr_b",
            effective_from=date(2026, 1, 1),
        )
        db_session.add(ver_b)
        db_session.flush()
    doc_b = db_session.execute(select(Document).where(Document.organization_id == ORG_B_ID)).scalars().first()
    src_b = _make_source(db_session, ORG_B_ID, "CLM-B-FK")
    if doc_b is None:
        sup_b = db_session.execute(select(Supplier).where(Supplier.organization_id == ORG_B_ID)).scalars().first()
        doc_b = Document(
            organization_id=ORG_B_ID,
            supplier_id=sup_b.id,
            contract_id=ctr_b.id,
            document_code="DOC-B-FK",
            file_name="b.pdf",
            category="Contract",
            uploaded_by="Tenant B",
            sha256_digest="b" * 64,
            storage_key="b/b.pdf",
        )
        db_session.add(doc_b)
        db_session.flush()
    assert ctr_a1 and ctr_a2 and ver_a1 and ver_a2 and ctr_b and ver_b and doc_b
    db_session.commit()

    # Item 4: Cross-tenant contract FK rejected even under bypass
    set_rls_bypass(db_session, True)
    with pytest.raises(IntegrityError):
        db_session.execute(
            text(
                "INSERT INTO contract_amendments "
                "(id, organization_id, contract_id, amendment_code, proposed_version_number, title, effective_from) "
                "VALUES (:id, :org_a, :ctr_b, 'AMD-XT-CTR', 'v2.0', 'Cross CTR', '2026-08-01')"
            ),
            {"id": uuid4(), "org_a": ORG_A_ID, "ctr_b": ctr_b.id},
        )
        db_session.flush()
    db_session.rollback()

    # Item 5: Cross-tenant version FK rejected (amendments + versions.supersedes_version_id)
    set_rls_bypass(db_session, True)
    with pytest.raises(IntegrityError):
        db_session.execute(
            text(
                "INSERT INTO contract_amendments "
                "(id, organization_id, contract_id, target_base_version_id, amendment_code, proposed_version_number, title, effective_from) "
                "VALUES (:id, :org_a, :ctr_a, :ver_b, 'AMD-XT-VER', 'v2.0', 'Cross VER', '2026-08-01')"
            ),
            {"id": uuid4(), "org_a": ORG_A_ID, "ctr_a": ctr_a1.id, "ver_b": ver_b.id},
        )
        db_session.flush()
    db_session.rollback()

    # Item 6: Cross-tenant document FK rejected
    set_rls_bypass(db_session, True)
    with pytest.raises(IntegrityError):
        db_session.execute(
            text(
                "INSERT INTO contract_amendments "
                "(id, organization_id, contract_id, source_document_id, amendment_code, proposed_version_number, title, effective_from) "
                "VALUES (:id, :org_a, :ctr_a, :doc_b, 'AMD-XT-DOC', 'v2.0', 'Cross DOC', '2026-08-01')"
            ),
            {"id": uuid4(), "org_a": ORG_A_ID, "ctr_a": ctr_a1.id, "doc_b": doc_b.id},
        )
        db_session.flush()
    db_session.rollback()

    # Item 7: Cross-tenant source_system_id FK rejected
    set_rls_bypass(db_session, True)
    with pytest.raises(IntegrityError):
        db_session.execute(
            text(
                "INSERT INTO contract_amendments "
                "(id, organization_id, contract_id, source_system_id, amendment_code, proposed_version_number, title, effective_from) "
                "VALUES (:id, :org_a, :ctr_a, :src_b, 'AMD-XT-SRC', 'v2.0', 'Cross SRC', '2026-08-01')"
            ),
            {"id": uuid4(), "org_a": ORG_A_ID, "ctr_a": ctr_a1.id, "src_b": src_b.id},
        )
        db_session.flush()
    db_session.rollback()

    # Item 8: current_version_id CANNOT point to another contract's version in the SAME tenant
    set_rls_bypass(db_session, True)
    with pytest.raises(IntegrityError):
        db_session.execute(
            text("UPDATE contracts SET current_version_id = :other_ver WHERE id = :ctr_a1"),
            {"other_ver": ver_a2.id, "ctr_a1": ctr_a1.id},
        )
        db_session.commit()
    db_session.rollback()


# ── 3. DIRECT SQL IMMUTABILITY TRIGGER & CONTROLLED TRANSITIONS (ITEMS 9–18) ─


def test_04_direct_sql_trigger_immutability_and_state_transitions(db_session: Session):
    set_rls_org_context(db_session, ORG_A_ID)
    sup = db_session.execute(select(Supplier).where(Supplier.organization_id == ORG_A_ID)).scalars().first()
    assert sup

    # Evergreen contract with NULL expiration_date, contract_owner, legal_reviewer (Section 4.3 check!)
    ctr = Contract(
        organization_id=ORG_A_ID,
        supplier_id=sup.id,
        contract_number="EVG-TEST-001",
        title="Evergreen CNC Tooling Supply Agreement",
        contract_type="Master Supply Agreement",
        status="Active",
        currency="EUR",
        total_contract_value=Decimal("500000.0000"),
        effective_date=date(2026, 1, 1),
        expiration_date=None,
        contract_owner=None,
        legal_reviewer=None,
        price_schedule=[{"skuCode": "TOOL-9", "contractedUnitPrice": "412.0000"}],
        sla_terms=[],
    )
    db_session.add(ctr)
    db_session.flush()

    doc1 = Document(
        organization_id=ORG_A_ID,
        supplier_id=sup.id,
        contract_id=ctr.id,
        document_code="DOC-EXEC-0007-V1",
        file_name="base_executed.pdf",
        category="Contract",
        uploaded_by="Legal",
        document_role="EXECUTED_CONTRACT",
        sha256_digest="a" * 64,
        storage_key="a/base_executed.pdf",
    )
    db_session.add(doc1)
    db_session.flush()

    v1_id = uuid4()
    v2_sched_id = uuid4()
    v3_dup_cur_id = uuid4()

    db_session.execute(
        text(
            "INSERT INTO contract_versions "
            "(id, organization_id, contract_id, sequence_number, version_number, amendment_code, "
            "version_kind, version_status, is_current, title, status, effective_from, effective_to, "
            "currency, total_contract_value_snapshot, price_schedule_snapshot, snapshot_provenance, "
            "executed_document_id, executed_document_sha256, executed_at) "
            "VALUES (:id, :org, :ctr, 1, 'v1.0', 'BASE', 'BASE', 'EFFECTIVE', TRUE, "
            "'Base Executed', 'Executed Active', '2026-01-01', NULL, 'EUR', 500000.0000, "
            "'[{\"skuCode\": \"TOOL-9\", \"unitPrice\": \"412.0000\"}]'::jsonb, 'SOURCE_VERIFIED', :doc, :sha, :ex_at)"
        ),
        {
            "id": v1_id,
            "org": ORG_A_ID,
            "ctr": ctr.id,
            "doc": doc1.id,
            "sha": doc1.sha256_digest,
            "ex_at": datetime(2026, 1, 1, 9, 0, tzinfo=timezone.utc),
        },
    )
    db_session.execute(
        text(
            "INSERT INTO contract_versions "
            "(id, organization_id, contract_id, sequence_number, version_number, amendment_code, "
            "version_kind, version_status, is_current, supersedes_version_id, title, status, "
            "effective_from, effective_to, currency, total_contract_value_snapshot, price_schedule_snapshot, snapshot_provenance) "
            "VALUES (:id, :org, :ctr, 2, 'v2.0', 'AMD-02', 'AMENDMENT', 'SCHEDULED', FALSE, :sup, "
            "'Scheduled Rate Update', 'Executed Active', '2026-07-01', NULL, 'EUR', 550000.0000, "
            "'[{\"skuCode\": \"TOOL-9\", \"unitPrice\": \"430.0000\"}]'::jsonb, 'SOURCE_VERIFIED')"
        ),
        {"id": v2_sched_id, "org": ORG_A_ID, "ctr": ctr.id, "sup": v1_id},
    )
    db_session.commit()

    # Re-apply RLS context for subsequent transactions
    set_rls_org_context(db_session, ORG_A_ID)

    # Item 9: Direct DELETE rejected (42501 privilege revoked / 55000 trigger)
    with pytest.raises(DBAPIError) as exc:
        db_session.execute(text("DELETE FROM contract_versions WHERE id = :id"), {"id": v1_id})
    _assert_denied_or_immutable(exc)
    db_session.rollback()
    set_rls_org_context(db_session, ORG_A_ID)

    # Item 10: Direct snapshot updates rejected
    for stmt in [
        "UPDATE contract_versions SET price_schedule_snapshot = '[]'::jsonb WHERE id = :id",
        "UPDATE contract_versions SET total_contract_value_snapshot = 999999.0000 WHERE id = :id",
        "UPDATE contract_versions SET sla_terms_snapshot = jsonb_build_array(jsonb_build_object('slaCode', 'S1')) WHERE id = :id",
        "UPDATE contract_versions SET currency = 'USD' WHERE id = :id",
        "UPDATE contract_versions SET commercial_delta = 100.0000 WHERE id = :id",
    ]:
        with pytest.raises(DBAPIError) as exc:
            db_session.execute(text(stmt), {"id": v1_id})
        _assert_denied_or_immutable(exc)
        db_session.rollback()
        set_rls_org_context(db_session, ORG_A_ID)

    # Item 11: Sequence changes rejected
    with pytest.raises(DBAPIError) as exc:
        db_session.execute(text("UPDATE contract_versions SET sequence_number = 99 WHERE id = :id"), {"id": v1_id})
    _assert_denied_or_immutable(exc)
    db_session.rollback()
    set_rls_org_context(db_session, ORG_A_ID)

    # Item 12: Version identity & effective_from changes rejected
    for stmt in [
        "UPDATE contract_versions SET version_number = 'v9.9' WHERE id = :id",
        "UPDATE contract_versions SET amendment_code = 'HACK' WHERE id = :id",
        "UPDATE contract_versions SET effective_from = '2025-01-01' WHERE id = :id",
    ]:
        with pytest.raises(DBAPIError) as exc:
            db_session.execute(text(stmt), {"id": v1_id})
        _assert_denied_or_immutable(exc)
        db_session.rollback()
        set_rls_org_context(db_session, ORG_A_ID)

    # Item 14: Replacing or clearing an already linked executed_document_id rejected
    doc2 = Document(
        organization_id=ORG_A_ID,
        supplier_id=sup.id,
        contract_id=ctr.id,
        document_code="DOC-TEST-SWAP",
        file_name="swap.pdf",
        category="Contract",
        uploaded_by="Admin",
        document_role="EXECUTED_AMENDMENT",
        sha256_digest="c" * 64,
        storage_key="a/swap.pdf",
    )
    db_session.add(doc2)
    db_session.commit()
    set_rls_org_context(db_session, ORG_A_ID)

    with pytest.raises(DBAPIError) as exc:
        db_session.execute(
            text("SELECT scc_attach_contract_version_document(:org, :ctr, :ver, :doc, :ex_at)"),
            {
                "org": ORG_A_ID,
                "ctr": ctr.id,
                "ver": v1_id,
                "doc": doc2.id,
                "ex_at": datetime(2026, 7, 1, 9, 0, tzinfo=timezone.utc),
            },
        )
    _assert_sqlstate_55000(exc)
    db_session.rollback()
    set_rls_org_context(db_session, ORG_A_ID)

    # Item 17: Partial unique index prevents TWO is_current = TRUE rows for same contract
    with pytest.raises((IntegrityError, DBAPIError)):
        db_session.execute(
            text(
                "INSERT INTO contract_versions "
                "(id, organization_id, contract_id, sequence_number, version_number, amendment_code, "
                "version_kind, version_status, is_current, title, effective_from) "
                "VALUES (:id, :org, :ctr, 3, 'v3.0', 'AMD-03', 'AMENDMENT', 'EFFECTIVE', TRUE, "
                "'Illegal Second Current', '2026-08-01')"
            ),
            {"id": v3_dup_cur_id, "org": ORG_A_ID, "ctr": ctr.id},
        )
        db_session.flush()
    db_session.rollback()
    set_rls_org_context(db_session, ORG_A_ID)

    # Item 18: Duplicate sequence_number rejected + sequence_number < 1 rejected
    with pytest.raises(IntegrityError):
        db_session.execute(
            text(
                "INSERT INTO contract_versions "
                "(id, organization_id, contract_id, sequence_number, version_number, amendment_code, "
                "version_kind, version_status, is_current, title, effective_from) "
                "VALUES (:id, :org, :ctr, 2, 'v2.1', 'AMD-2B', 'AMENDMENT', 'SCHEDULED', FALSE, "
                "'Dup Seq', '2026-09-01')"
            ),
            {"id": uuid4(), "org": ORG_A_ID, "ctr": ctr.id},
        )
        db_session.flush()
    db_session.rollback()
    set_rls_org_context(db_session, ORG_A_ID)

    with pytest.raises(IntegrityError):
        db_session.execute(
            text(
                "INSERT INTO contract_versions "
                "(id, organization_id, contract_id, sequence_number, version_number, amendment_code, "
                "version_kind, version_status, is_current, title, effective_from) "
                "VALUES (:id, :org, :ctr, 0, 'v0.0', 'ZERO', 'BASE', 'SCHEDULED', FALSE, "
                "'Zero Seq', '2026-09-01')"
            ),
            {"id": uuid4(), "org": ORG_A_ID, "ctr": ctr.id},
        )
        db_session.flush()
    db_session.rollback()
    set_rls_org_context(db_session, ORG_A_ID)

    # Item 16: Controlled transitions work via authorized SECURITY DEFINER functions
    db_session.execute(
        text("SELECT scc_attach_contract_version_document(:org, :ctr, :ver, :doc, :ex_at)"),
        {
            "org": ORG_A_ID,
            "ctr": ctr.id,
            "ver": v2_sched_id,
            "doc": doc2.id,
            "ex_at": datetime(2026, 6, 15, 10, 0, tzinfo=timezone.utc),
        },
    )
    db_session.execute(
        text("SELECT scc_supersede_contract_version(:org, :ctr, :ver, '2026-07-01')"),
        {"org": ORG_A_ID, "ctr": ctr.id, "ver": v1_id},
    )
    db_session.execute(
        text("SELECT scc_activate_scheduled_contract_version(:org, :ctr, :ver)"),
        {"org": ORG_A_ID, "ctr": ctr.id, "ver": v2_sched_id},
    )
    db_session.commit()
    set_rls_org_context(db_session, ORG_A_ID)

    # Item 13: Reopening closed effective_to on v1 is REJECTED
    for new_end in [date(2027, 1, 1)]:
        with pytest.raises(DBAPIError) as exc:
            db_session.execute(
                text("SELECT scc_supersede_contract_version(:org, :ctr, :ver, :e)"),
                {"org": ORG_A_ID, "ctr": ctr.id, "ver": v1_id, "e": new_end},
            )
        _assert_sqlstate_55000(exc)
        db_session.rollback()
        set_rls_org_context(db_session, ORG_A_ID)

    # Item 15: Invalid state transitions rejected
    for call_sql, ver_id in [
        ("SELECT scc_activate_scheduled_contract_version(:org, :ctr, :ver)", v1_id),
        ("SELECT scc_activate_scheduled_contract_version(:org, :ctr, :ver)", v2_sched_id),
        ("UPDATE contract_versions SET is_current = FALSE WHERE id = :ver", v2_sched_id),
    ]:
        with pytest.raises(DBAPIError) as exc:
            db_session.execute(text(call_sql), {"org": ORG_A_ID, "ctr": ctr.id, "ver": ver_id})
        _assert_denied_or_immutable(exc)
        db_session.rollback()
        set_rls_org_context(db_session, ORG_A_ID)

    # Item 16 cont'd: EFFECTIVE -> TERMINATED valid
    db_session.execute(
        text("SELECT scc_terminate_contract_version(:org, :ctr, :ver, '2026-12-01')"),
        {"org": ORG_A_ID, "ctr": ctr.id, "ver": v2_sched_id},
    )
    db_session.commit()
    set_rls_org_context(db_session, ORG_A_ID)

    # TERMINATED -> EFFECTIVE rejected
    with pytest.raises(DBAPIError) as exc:
        db_session.execute(
            text("SELECT scc_activate_scheduled_contract_version(:org, :ctr, :ver)"),
            {"org": ORG_A_ID, "ctr": ctr.id, "ver": v2_sched_id},
        )
    _assert_sqlstate_55000(exc)
    db_session.rollback()


# ── 4. AMENDMENT SoD, ISO-4217 & HISTORICAL ASSURANCE RUNS (ITEMS 19–20) ─────


def test_05_amendment_sod_currency_and_historical_assurance_runs(db_session: Session):
    set_rls_org_context(db_session, ORG_A_ID)
    ctr = db_session.execute(select(Contract).where(Contract.organization_id == ORG_A_ID)).scalars().first()
    users = db_session.execute(select(User).where(User.organization_id == ORG_A_ID)).scalars().all()
    assert ctr and len(users) >= 2
    u1, u2 = users[0], users[1]

    # Item 19: Manual fallback amendment fails SoD when submitted_by_id == executed_by_id
    with pytest.raises(IntegrityError):
        db_session.add(
            ContractAmendment(
                organization_id=ORG_A_ID,
                contract_id=ctr.id,
                amendment_code="AMD-SOD-FAIL",
                proposed_version_number="v2.0",
                title="Self Executed Amendment",
                effective_from=date(2026, 7, 1),
                origin_type="MANUAL_FALLBACK",
                submitted_by_id=u1.id,
                executed_by_id=u1.id,
                amendment_state="EXECUTED",
            )
        )
        db_session.flush()
    db_session.rollback()
    set_rls_org_context(db_session, ORG_A_ID)

    # Different submitter & executor succeeds; signed negative commercial_delta succeeds
    amd_ok = ContractAmendment(
        organization_id=ORG_A_ID,
        contract_id=ctr.id,
        amendment_code="AMD-SOD-PASS",
        proposed_version_number="v2.0",
        title="Volume Rebate Price Reduction",
        effective_from=date(2026, 7, 1),
        commercial_delta=Decimal("-25000.0000"),
        currency="EUR",
        origin_type="MANUAL_FALLBACK",
        submitted_by_id=u1.id,
        executed_by_id=u2.id,
        amendment_state="APPROVED",
    )
    db_session.add(amd_ok)
    db_session.flush()
    assert amd_ok.commercial_delta == Decimal("-25000.0000")

    # Non-ISO-4217 currency rejected
    with pytest.raises(IntegrityError):
        db_session.execute(
            text(
                "INSERT INTO contract_amendments "
                "(id, organization_id, contract_id, amendment_code, proposed_version_number, "
                "title, effective_from, currency) "
                "VALUES (:id, :org, :ctr, 'AMD-BAD-CCY', 'v2.0', 'Invalid Currency', '2026-08-01', 'ZZZ')"
            ),
            {"id": uuid4(), "org": ORG_A_ID, "ctr": ctr.id},
        )
        db_session.flush()
    db_session.rollback()
    set_rls_org_context(db_session, ORG_A_ID)

    # Item 20: Existing seeded AssuranceRun retains contract_version_id = NULL untouched
    runs = db_session.execute(select(AssuranceRun).where(AssuranceRun.organization_id == ORG_A_ID)).scalars().all()
    assert len(runs) >= 1
    assert all(r.contract_version_id is None for r in runs)

    # New AssuranceRun can bind to a ContractVersion; cross-tenant version binding rejected
    ver_a = (
        db_session.execute(select(ContractVersion).where(ContractVersion.organization_id == ORG_A_ID))
        .scalars()
        .first()
    )
    set_rls_bypass(db_session, True)
    ver_b = (
        db_session.execute(select(ContractVersion).where(ContractVersion.organization_id == ORG_B_ID))
        .scalars()
        .first()
    )
    if ver_b is None:
        ctr_b = db_session.execute(select(Contract).where(Contract.organization_id == ORG_B_ID)).scalars().first()
        ver_b = ContractVersion(
            organization_id=ORG_B_ID,
            contract_id=ctr_b.id,
            sequence_number=1,
            version_number="v1.0",
            amendment_code="BASE",
            version_status="EFFECTIVE",
            is_current=True,
            title="Baseline B",
            effective_from=date(2026, 1, 1),
        )
        db_session.add(ver_b)
        db_session.flush()
    assert ver_a and ver_b
    sup_a = db_session.execute(select(Supplier).where(Supplier.organization_id == ORG_A_ID)).scalars().first()
    with pytest.raises(IntegrityError):
        db_session.add(
            AssuranceRun(
                organization_id=ORG_A_ID,
                supplier_id=sup_a.id,
                contract_id=ctr.id,
                contract_version_id=ver_b.id,
                run_code="RUN-XT-0007",
                entry_point="On-demand Investigation",
                business_module="Goods Assurance",
                period_start=date(2026, 1, 1),
                period_end=date(2026, 1, 31),
                initiated_by="Test",
                outcome="PASS",
                dedupe_key=f"xt-{uuid4()}",
            )
        )
        db_session.flush()
    db_session.rollback()


# ── 5. CONSERVATIVE BACKFILL & ROUND-TRIP TEST (0007 -> 0006 -> 0007) ────────


def test_06_conservative_backfill_provenance_and_roundtrip(pg_engine, admin_pg_engine):
    assert "test" in TEST_DATABASE_URL.lower()

    # 1. Downgrade to 0006 cleanly via admin/migrator role
    down = run_alembic_as_admin("downgrade", "0006_supplier_foundation")
    assert down.returncode == 0, f"Downgrade to 0006 failed:\n{down.stdout}\n{down.stderr}"
    sync_test_runtime_privileges(admin_pg_engine)

    # Verify clean 0006 schema without 0007 objects
    insp_0006 = sa_inspect(pg_engine)
    assert "contract_amendments" not in insp_0006.get_table_names(schema="public")
    assert "contract_version_id" not in {c["name"] for c in insp_0006.get_columns("assurance_runs")}
    assert "contract_version_id" not in {c["name"] for c in insp_0006.get_columns("documents")}
    assert "sequence_number" not in {c["name"] for c in insp_0006.get_columns("contract_versions")}

    # Seed at 0006: (a) a multi-version contract (2 legacy versions) and verify historical
    # provenance classification during 0006 -> 0007 upgrade
    multi_ctr_id = uuid4()
    v1_legacy_id = uuid4()
    v2_legacy_id = uuid4()
    with admin_pg_engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.rls_bypass', 'on', true)"))
        sup_a_id = conn.execute(
            text("SELECT id FROM suppliers WHERE organization_id = :org LIMIT 1"), {"org": ORG_A_ID}
        ).scalar_one()
        conn.execute(
            text(
                "INSERT INTO contracts (id, organization_id, supplier_id, contract_number, title, contract_type, "
                "status, currency, total_contract_value, ytd_invoiced_spend, effective_date, expiration_date, "
                "payment_terms, covered_plants, contract_owner, legal_reviewer, price_schedule, sla_terms) "
                "VALUES (:id, :org, :sup, 'LEGACY-MULTI-01', 'Legacy Multi Version Test', 'Master Supply Agreement', "
                "'Active', 'USD', 250000.0000, 0.0000, '2026-01-01', '2026-12-31', 'Net 30', '[]'::jsonb, "
                "'Owner', 'Legal', jsonb_build_array(jsonb_build_object('skuCode', 'HIST-SKU', 'unitPrice', 99.0)), '[]'::jsonb)"
            ),
            {"id": multi_ctr_id, "org": ORG_A_ID, "sup": sup_a_id},
        )
        conn.execute(
            text(
                "INSERT INTO contract_versions (id, organization_id, contract_id, version_number, amendment_code, "
                "title, status, effective_from, effective_to, commercial_delta, clause_summary) "
                "VALUES (:id, :org, :ctr, 'v1.0', 'BASE', 'Original Terms', 'Superseded', '2026-01-01', '2026-05-01', 0.0000, 'Old')"
            ),
            {"id": v1_legacy_id, "org": ORG_A_ID, "ctr": multi_ctr_id},
        )
        conn.execute(
            text(
                "INSERT INTO contract_versions (id, organization_id, contract_id, version_number, amendment_code, "
                "title, status, effective_from, effective_to, commercial_delta, clause_summary) "
                "VALUES (:id, :org, :ctr, 'v2.0', 'AMD-01', 'Current Amended Terms', 'Executed Active', '2026-05-01', '2026-12-31', 50000.0000, 'Amended')"
            ),
            {"id": v2_legacy_id, "org": ORG_A_ID, "ctr": multi_ctr_id},
        )

    # 2. Re-upgrade 0006 -> 0007 and then to head (0008)
    up = run_alembic_as_admin("upgrade", "0007_contract_versioning")
    assert up.returncode == 0, f"Upgrade 0006->0007 failed:\n{up.stdout}\n{up.stderr}"

    up_head = run_alembic_as_admin("upgrade", "head")
    assert up_head.returncode == 0, f"Upgrade 0007->head failed:\n{up_head.stdout}\n{up_head.stderr}"

    with pg_engine.connect() as conn:
        conn.execute(text("SELECT set_config('app.rls_bypass', 'on', true)"))
        rows = conn.execute(
            text(
                "SELECT id, sequence_number, version_status, is_current, snapshot_provenance, price_schedule_snapshot "
                "FROM contract_versions WHERE contract_id = :ctr ORDER BY sequence_number"
            ),
            {"ctr": multi_ctr_id},
        ).fetchall()
        assert len(rows) == 2
        assert rows[0][0] == v1_legacy_id
        assert rows[0][1] == 1
        assert rows[0][2] == "SUPERSEDED"
        assert rows[0][3] is False
        assert rows[0][4] == "INFERRED_UNVERIFIED"
        assert rows[0][5] == []

        assert rows[1][0] == v2_legacy_id
        assert rows[1][1] == 2
        assert rows[1][2] == "EFFECTIVE"
        assert rows[1][3] is True
        assert rows[1][4] == "BASELINE_CAPTURED"
        assert len(rows[1][5]) == 1

        cur_ver = conn.execute(
            text("SELECT current_version_id FROM contracts WHERE id = :ctr"), {"ctr": multi_ctr_id}
        ).scalar_one()
        assert cur_ver == v2_legacy_id
