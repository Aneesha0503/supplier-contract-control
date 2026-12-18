"""Task 2D.4.5C-R2 — Contract Version Lifecycle Security Hardening Tests.

Proves PostgreSQL privilege separation, non-login SECURITY DEFINER lifecycle
boundaries (`scc_lifecycle_owner`), executed-document & checksum integrity,
coupled effective interval closure, org business-date activation gating, the full
scheduled cancellation + CORRECTION version workflow, and preservation of historical
assurance runs against the isolated `supplier_contract_control_test` database.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.database import clear_rls_context, set_rls_bypass, set_rls_org_context
from app.models.entities import (
    AssuranceRun,
    AuditLog,
    Contract,
    ContractAmendment,
    ContractVersion,
    Document,
    Organization,
    Supplier,
    User,
)
from app.seed import ORG_A_ID, ORG_B_ID
from tests.conftest import TEST_DATABASE_URL, run_alembic_as_admin


def _sqlstate(exc_info) -> str | None:
    err = exc_info.value
    orig = getattr(err, "orig", None)
    return getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)


def _assert_sqlstate(exc_info, *expected: str) -> None:
    code = _sqlstate(exc_info)
    if code is not None:
        assert code in expected, f"Expected SQLSTATE {expected}, got {code}: {exc_info.value}"
    else:
        msg = str(exc_info.value).lower()
        assert any(tok in msg for tok in ("permission denied", "55000", "42501", "rejected"))


def _make_contract_with_v1(
    db: Session,
    *,
    org_id: UUID = ORG_A_ID,
    contract_number: str,
    effective_from: date,
    unit_price: str = "412.0000",
    doc_role: str = "EXECUTED_CONTRACT",
    doc_sha: str | None = None,
) -> tuple[Supplier, Contract, Document, UUID]:
    sup = db.execute(select(Supplier).where(Supplier.organization_id == org_id)).scalars().first()
    assert sup is not None
    ctr = Contract(
        organization_id=org_id,
        supplier_id=sup.id,
        contract_number=contract_number,
        title=f"Hardened Agreement {contract_number}",
        contract_type="Master Supply Agreement",
        status="Active",
        currency="USD",
        total_contract_value=Decimal("500000.0000"),
        effective_date=effective_from,
        expiration_date=None,
        price_schedule=[{"skuCode": "SKU-CNC-01", "contractedUnitPrice": unit_price}],
        sla_terms=[],
    )
    db.add(ctr)
    db.flush()

    sha = doc_sha or ("a" * 64)
    doc = Document(
        organization_id=org_id,
        supplier_id=sup.id,
        contract_id=ctr.id,
        document_code=f"DOC-{contract_number}-V1",
        file_name=f"{contract_number}_v1.pdf",
        category="Contract",
        uploaded_by="Legal Counsel",
        document_role=doc_role,
        sha256_digest=sha,
        storage_key=f"{org_id}/{contract_number}_v1.pdf",
    )
    db.add(doc)
    db.flush()

    v1_id = uuid4()
    db.execute(
        text(
            "INSERT INTO contract_versions "
            "(id, organization_id, contract_id, sequence_number, version_number, amendment_code, "
            "version_kind, version_status, is_current, title, status, effective_from, effective_to, "
            "currency, total_contract_value_snapshot, price_schedule_snapshot, snapshot_provenance, "
            "executed_document_id, executed_document_sha256, executed_at) "
            "VALUES (:id, :org, :ctr, 1, 'v1.0', 'BASE', 'BASE', 'EFFECTIVE', TRUE, "
            "'Base Executed Agreement', 'Executed Active', :eff, NULL, 'USD', 500000.0000, "
            ":sched, 'SOURCE_VERIFIED', :doc, :sha, :ex_at)"
        ),
        {
            "id": v1_id,
            "org": org_id,
            "ctr": ctr.id,
            "eff": effective_from,
            "sched": f'[{{"skuCode": "SKU-CNC-01", "contractedUnitPrice": "{unit_price}"}}]',
            "doc": doc.id,
            "sha": sha,
            "ex_at": datetime(2026, 1, 1, 9, 0, tzinfo=timezone.utc),
        },
    )
    db.execute(
        text("UPDATE contracts SET current_version_id = :ver WHERE id = :ctr AND organization_id = :org"),
        {"ver": v1_id, "ctr": ctr.id, "org": org_id},
    )
    db.commit()
    return sup, ctr, doc, v1_id


def _org_business_date(db: Session, org_id: UUID) -> date:
    return db.execute(
        text(
            "SELECT (CURRENT_TIMESTAMP AT TIME ZONE COALESCE(NULLIF(default_timezone, ''), 'America/Chicago'))::date "
            "FROM organizations WHERE id = :org"
        ),
        {"org": org_id},
    ).scalar_one()


# ── 1. PRIVILEGE SEPARATION & SECURITY DEFINER METADATA ─────────────────────


def test_01_privileges_and_security_definer_role_hardening(pg_engine, db_session: Session):
    with pg_engine.connect() as conn:
        rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        assert rev == "0008_cv_lifecycle_hardening"

        # Dedicated non-login role exists with NOINHERIT, NOBYPASSRLS, NOLOGIN
        role_row = conn.execute(
            text(
                "SELECT rolcanlogin, rolinherit, rolsuper, rolcreaterole, rolcreatedb, rolbypassrls "
                "FROM pg_roles WHERE rolname = 'scc_lifecycle_owner'"
            )
        ).one()
        assert tuple(role_row) == (False, False, False, False, False, False)

        # scc_app is NOT a member of scc_lifecycle_owner
        member_cnt = conn.execute(
            text(
                "SELECT count(*) FROM pg_auth_members am "
                "JOIN pg_roles r ON r.oid = am.roleid "
                "JOIN pg_roles m ON m.oid = am.member "
                "WHERE r.rolname = 'scc_lifecycle_owner' AND m.rolname = 'scc_app'"
            )
        ).scalar_one()
        assert member_cnt == 0

        # scc_app does NOT own contract_versions and holds ONLY SELECT + INSERT
        table_owner = conn.execute(
            text("SELECT tableowner FROM pg_tables WHERE schemaname = 'public' AND tablename = 'contract_versions'")
        ).scalar_one()
        assert table_owner != "scc_app"

        app_privs = {
            r[0]
            for r in conn.execute(
                text(
                    "SELECT privilege_type FROM information_schema.table_privileges "
                    "WHERE table_schema = 'public' AND table_name = 'contract_versions' AND grantee = 'scc_app'"
                )
            ).fetchall()
        }
        assert app_privs == {"SELECT", "INSERT"}

        public_privs = conn.execute(
            text(
                "SELECT count(*) FROM information_schema.table_privileges "
                "WHERE table_schema = 'public' AND table_name = 'contract_versions' AND grantee = 'PUBLIC'"
            )
        ).scalar_one()
        assert public_privs == 0

        # All 4 lifecycle procedures are SECURITY DEFINER, owned by scc_lifecycle_owner, fixed search_path
        expected_fns = {
            "scc_attach_contract_version_document",
            "scc_supersede_contract_version",
            "scc_activate_scheduled_contract_version",
            "scc_terminate_contract_version",
        }
        fn_rows = conn.execute(
            text(
                "SELECT p.proname, pg_get_userbyid(p.proowner), p.prosecdef, p.proconfig "
                "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
                "WHERE n.nspname = 'public' AND p.proname = ANY(:fns)"
            ),
            {"fns": sorted(expected_fns)},
        ).fetchall()
        assert {r[0] for r in fn_rows} == expected_fns
        for name, owner, secdef, cfg in fn_rows:
            assert owner == "scc_lifecycle_owner", f"{name} owner={owner}"
            assert secdef is True, f"{name} must be SECURITY DEFINER"
            assert cfg and any("search_path=pg_catalog, public" in item for item in cfg), (
                f"{name} unsafe proconfig={cfg}"
            )


def test_02_direct_sql_bypass_and_set_config_spoof_denied_for_scc_app(db_session: Session):
    set_rls_org_context(db_session, ORG_A_ID)
    _, ctr, _, v1_id = _make_contract_with_v1(
        db_session, contract_number="SEC-BYPASS-01", effective_from=date(2026, 1, 1)
    )
    set_rls_org_context(db_session, ORG_A_ID)

    # 1. Direct UPDATE denied (SQLSTATE 42501)
    for sql in [
        "UPDATE contract_versions SET version_status = 'SUPERSEDED', is_current = FALSE, effective_to = '2026-06-01' WHERE id = :id",
        "UPDATE contract_versions SET effective_to = '2026-06-01' WHERE id = :id",
        "UPDATE contract_versions SET total_contract_value_snapshot = 1.0000 WHERE id = :id",
        "DELETE FROM contract_versions WHERE id = :id",
    ]:
        with pytest.raises(DBAPIError) as exc:
            db_session.execute(text(sql), {"id": v1_id})
        _assert_sqlstate(exc, "42501")
        db_session.rollback()
        set_rls_org_context(db_session, ORG_A_ID)

    # 2. Caller-settable GUC spoof + UPDATE still DENIED
    with pytest.raises(DBAPIError) as exc:
        db_session.execute(text("SELECT set_config('scc.cv_op_context', 'SUPERSEDE', true)"))
        db_session.execute(
            text(
                "UPDATE contract_versions SET version_status = 'SUPERSEDED', is_current = FALSE, "
                "effective_to = '2026-06-01' WHERE id = :id"
            ),
            {"id": v1_id},
        )
    _assert_sqlstate(exc, "42501")
    db_session.rollback()
    set_rls_org_context(db_session, ORG_A_ID)

    # 3. scc_app cannot SET ROLE, cannot DROP trigger, cannot TRUNCATE, and self-GRANT grants nothing
    for ddl in [
        "SET ROLE scc_lifecycle_owner",
        "DROP TRIGGER trg_contract_versions_immutable ON contract_versions",
        "TRUNCATE TABLE contract_versions",
    ]:
        with pytest.raises(DBAPIError) as exc:
            db_session.execute(text(ddl))
        _assert_sqlstate(exc, "42501")
        db_session.rollback()
        set_rls_org_context(db_session, ORG_A_ID)

    # In PostgreSQL, non-owner GRANT emits WARNING without raising; verify ZERO UPDATE granted
    db_session.execute(text("GRANT UPDATE ON contract_versions TO scc_app"))
    db_session.commit()
    set_rls_org_context(db_session, ORG_A_ID)
    privs_after = {
        r[0]
        for r in db_session.execute(
            text(
                "SELECT privilege_type FROM information_schema.table_privileges "
                "WHERE table_schema = 'public' AND table_name = 'contract_versions' AND grantee = 'scc_app'"
            )
        ).fetchall()
    }
    assert privs_after == {"SELECT", "INSERT"}
    with pytest.raises(DBAPIError) as exc:
        db_session.execute(text("UPDATE contract_versions SET is_current = FALSE WHERE id = :id"), {"id": v1_id})
    _assert_sqlstate(exc, "42501")
    db_session.rollback()


# ── 2. CROSS-TENANT, CROSS-CONTRACT & MISSING CONTEXT BLOCKING ──────────────


def test_03_cross_tenant_cross_contract_and_missing_context_fail(db_session: Session):
    set_rls_org_context(db_session, ORG_A_ID)
    _, ctr_a1, doc_a1, v1_a1 = _make_contract_with_v1(
        db_session, org_id=ORG_A_ID, contract_number="XT-A1", effective_from=date(2026, 1, 1)
    )
    ctr_a1_id = ctr_a1.id
    doc_a1_id = doc_a1.id

    set_rls_org_context(db_session, ORG_A_ID)
    _, ctr_a2, _, v1_a2 = _make_contract_with_v1(
        db_session, org_id=ORG_A_ID, contract_number="XT-A2", effective_from=date(2026, 1, 1)
    )
    ctr_a2_id = ctr_a2.id

    set_rls_org_context(db_session, ORG_B_ID)
    _, ctr_b, doc_b, v1_b = _make_contract_with_v1(
        db_session, org_id=ORG_B_ID, contract_number="XT-B1", effective_from=date(2026, 1, 1)
    )

    # Missing tenant context fails
    clear_rls_context(db_session)
    with pytest.raises(DBAPIError) as exc:
        db_session.execute(
            text("SELECT scc_supersede_contract_version(:org, :ctr, :ver, '2026-06-01')"),
            {"org": ORG_A_ID, "ctr": ctr_a1_id, "ver": v1_a1},
        )
    _assert_sqlstate(exc, "42501")
    db_session.rollback()

    # Cross-tenant call under Org B context targeting Org A fails
    set_rls_org_context(db_session, ORG_B_ID)
    with pytest.raises(DBAPIError) as exc:
        db_session.execute(
            text("SELECT scc_supersede_contract_version(:org, :ctr, :ver, '2026-06-01')"),
            {"org": ORG_A_ID, "ctr": ctr_a1_id, "ver": v1_a1},
        )
    _assert_sqlstate(exc, "42501")
    db_session.rollback()

    # Cross-contract version mismatch inside SAME tenant fails
    set_rls_org_context(db_session, ORG_A_ID)
    with pytest.raises(DBAPIError) as exc:
        db_session.execute(
            text("SELECT scc_supersede_contract_version(:org, :ctr, :ver, '2026-06-01')"),
            {"org": ORG_A_ID, "ctr": ctr_a2_id, "ver": v1_a1},
        )
    _assert_sqlstate(exc, "55000")
    db_session.rollback()

    # Cross-contract executed document attachment inside SAME tenant fails
    set_rls_org_context(db_session, ORG_A_ID)
    v2_a2 = uuid4()
    db_session.execute(
        text(
            "INSERT INTO contract_versions "
            "(id, organization_id, contract_id, sequence_number, version_number, amendment_code, "
            "version_kind, version_status, is_current, title, effective_from) "
            "VALUES (:id, :org, :ctr, 2, 'v2.0', 'AMD-A2', 'AMENDMENT', 'SCHEDULED', FALSE, 'Sched', '2026-05-01')"
        ),
        {"id": v2_a2, "org": ORG_A_ID, "ctr": ctr_a2_id},
    )
    db_session.flush()
    with pytest.raises(DBAPIError) as exc:
        db_session.execute(
            text("SELECT scc_attach_contract_version_document(:org, :ctr, :ver, :doc, :ts)"),
            {
                "org": ORG_A_ID,
                "ctr": ctr_a2_id,
                "ver": v2_a2,
                "doc": doc_a1_id,  # belongs to ctr_a1, NOT ctr_a2
                "ts": datetime(2026, 4, 15, tzinfo=timezone.utc),
            },
        )
    _assert_sqlstate(exc, "55000")
    db_session.rollback()


# ── 3. EXECUTED-DOCUMENT ROLE, CHECKSUM PARITY & IMMUTABILITY ───────────────


def test_04_executed_document_validation_and_checksum_integrity(db_session: Session):
    set_rls_org_context(db_session, ORG_A_ID)
    sup, ctr, _, v1_id = _make_contract_with_v1(
        db_session, contract_number="DOC-CHK-01", effective_from=date(2026, 1, 1)
    )
    set_rls_org_context(db_session, ORG_A_ID)

    # Bad role, bad hash, and orphan doc
    bad_role_doc = Document(
        organization_id=ORG_A_ID,
        supplier_id=sup.id,
        contract_id=ctr.id,
        document_code="DOC-BAD-ROLE",
        file_name="notes.pdf",
        category="Contract",
        uploaded_by="Legal",
        document_role="SUPPORTING_EVIDENCE",
        sha256_digest="b" * 64,
        storage_key="a/notes.pdf",
    )
    proposed_role_doc = Document(
        organization_id=ORG_A_ID,
        supplier_id=sup.id,
        contract_id=ctr.id,
        document_code="DOC-PROPOSED",
        file_name="redline.pdf",
        category="Amendment",
        uploaded_by="Legal",
        document_role="PROPOSED_AMENDMENT",
        sha256_digest="c" * 64,
        storage_key="a/redline.pdf",
    )
    bad_sha_doc = Document(
        organization_id=ORG_A_ID,
        supplier_id=sup.id,
        contract_id=ctr.id,
        document_code="DOC-BAD-SHA",
        file_name="corrupt.pdf",
        category="Amendment",
        uploaded_by="Legal",
        document_role="EXECUTED_AMENDMENT",
        sha256_digest="not-a-valid-sha256",
        storage_key="a/corrupt.pdf",
    )
    orphan_doc = Document(
        organization_id=ORG_A_ID,
        supplier_id=sup.id,
        contract_id=None,
        document_code="DOC-ORPHAN",
        file_name="orphan.pdf",
        category="Amendment",
        uploaded_by="Legal",
        document_role="EXECUTED_AMENDMENT",
        sha256_digest="d" * 64,
        storage_key="a/orphan.pdf",
    )
    valid_sig_cert = Document(
        organization_id=ORG_A_ID,
        supplier_id=sup.id,
        contract_id=ctr.id,
        document_code="DOC-SIG-CERT",
        file_name="docusign_cert.pdf",
        category="Amendment",
        uploaded_by="Legal",
        document_role="SIGNATURE_CERTIFICATE",
        sha256_digest="E" * 64,  # uppercase hex normalized to lowercase on copy
        storage_key="a/docusign_cert.pdf",
    )
    db_session.add_all([bad_role_doc, proposed_role_doc, bad_sha_doc, orphan_doc, valid_sig_cert])
    db_session.commit()

    set_rls_org_context(db_session, ORG_A_ID)
    v2_id = uuid4()
    db_session.execute(
        text(
            "INSERT INTO contract_versions "
            "(id, organization_id, contract_id, sequence_number, version_number, amendment_code, "
            "version_kind, version_status, is_current, supersedes_version_id, title, effective_from) "
            "VALUES (:id, :org, :ctr, 2, 'v2.0', 'AMD-02', 'AMENDMENT', 'SCHEDULED', FALSE, :sup, "
            "'Late Executed Doc Target', '2026-06-01')"
        ),
        {"id": v2_id, "org": ORG_A_ID, "ctr": ctr.id, "sup": v1_id},
    )
    db_session.commit()

    # Direct INSERT with mismatched SHA-256 rejected
    set_rls_org_context(db_session, ORG_A_ID)
    with pytest.raises(DBAPIError) as exc:
        db_session.execute(
            text(
                "INSERT INTO contract_versions "
                "(id, organization_id, contract_id, sequence_number, version_number, amendment_code, "
                "version_kind, version_status, is_current, title, effective_from, "
                "executed_document_id, executed_document_sha256) "
                "VALUES (:id, :org, :ctr, 3, 'v3.0', 'AMD-03', 'AMENDMENT', 'SCHEDULED', FALSE, "
                "'Mismatched Hash', '2026-07-01', :doc, :wrong_sha)"
            ),
            {"id": uuid4(), "org": ORG_A_ID, "ctr": ctr.id, "doc": valid_sig_cert.id, "wrong_sha": "f" * 64},
        )
    _assert_sqlstate(exc, "55000")
    db_session.rollback()

    # Attachment rejections: invalid roles, bad sha, missing contract link, missing executed_at
    exec_ts = datetime(2026, 5, 25, 14, 30, tzinfo=timezone.utc)
    for bad_doc_id, ts in [
        (bad_role_doc.id, exec_ts),
        (proposed_role_doc.id, exec_ts),
        (bad_sha_doc.id, exec_ts),
        (orphan_doc.id, exec_ts),
        (valid_sig_cert.id, None),  # missing executed_at rejected
    ]:
        set_rls_org_context(db_session, ORG_A_ID)
        with pytest.raises(DBAPIError) as exc:
            db_session.execute(
                text("SELECT scc_attach_contract_version_document(:org, :ctr, :ver, :doc, :ts)"),
                {"org": ORG_A_ID, "ctr": ctr.id, "ver": v2_id, "doc": bad_doc_id, "ts": ts},
            )
        _assert_sqlstate(exc, "55000")
        db_session.rollback()

    # Valid atomic attachment copies lowercase SHA-256 and sets executed_at
    set_rls_org_context(db_session, ORG_A_ID)
    db_session.execute(
        text("SELECT scc_attach_contract_version_document(:org, :ctr, :ver, :doc, :ts)"),
        {"org": ORG_A_ID, "ctr": ctr.id, "ver": v2_id, "doc": valid_sig_cert.id, "ts": exec_ts},
    )
    db_session.commit()

    set_rls_org_context(db_session, ORG_A_ID)
    doc_id_after, sha_after, ts_after = db_session.execute(
        text("SELECT executed_document_id, executed_document_sha256, executed_at FROM contract_versions WHERE id = :id"),
        {"id": v2_id},
    ).one()
    assert doc_id_after == valid_sig_cert.id
    assert sha_after == "e" * 64
    assert ts_after == exec_ts

    # Replacement or removal after attachment is rejected (both lifecycle fn & direct SQL)
    another_exec_doc = Document(
        organization_id=ORG_A_ID,
        supplier_id=sup.id,
        contract_id=ctr.id,
        document_code="DOC-REPLACE",
        file_name="replace.pdf",
        category="Amendment",
        uploaded_by="Legal",
        document_role="EXECUTED_AMENDMENT",
        sha256_digest="1" * 64,
        storage_key="a/replace.pdf",
    )
    db_session.add(another_exec_doc)
    db_session.commit()

    set_rls_org_context(db_session, ORG_A_ID)
    with pytest.raises(DBAPIError) as exc:
        db_session.execute(
            text("SELECT scc_attach_contract_version_document(:org, :ctr, :ver, :doc, :ts)"),
            {"org": ORG_A_ID, "ctr": ctr.id, "ver": v2_id, "doc": another_exec_doc.id, "ts": exec_ts},
        )
    _assert_sqlstate(exc, "55000")
    db_session.rollback()

    set_rls_org_context(db_session, ORG_A_ID)
    with pytest.raises(DBAPIError) as exc:
        db_session.execute(
            text("UPDATE contract_versions SET executed_document_sha256 = NULL WHERE id = :id"),
            {"id": v2_id},
        )
    _assert_sqlstate(exc, "42501")
    db_session.rollback()


# ── 4. INTERVAL CLOSURE & BUSINESS-DATE ACTIVATION GATING ────────────────────


def test_05_interval_closure_and_future_activation_date_gating(db_session: Session):
    set_rls_org_context(db_session, ORG_A_ID)
    today_org = _org_business_date(db_session, ORG_A_ID)
    sup, ctr, _, v1_id = _make_contract_with_v1(
        db_session, contract_number="DATE-GATE-01", effective_from=today_org - timedelta(days=90)
    )
    set_rls_org_context(db_session, ORG_A_ID)

    doc_future = Document(
        organization_id=ORG_A_ID,
        supplier_id=sup.id,
        contract_id=ctr.id,
        document_code="DOC-FUTURE-01",
        file_name="future.pdf",
        category="Amendment",
        uploaded_by="Legal",
        document_role="EXECUTED_AMENDMENT",
        sha256_digest="f" * 64,
        storage_key="a/future.pdf",
    )
    db_session.add(doc_future)
    db_session.commit()

    future_eff = today_org + timedelta(days=15)
    v2_future_id = uuid4()
    set_rls_org_context(db_session, ORG_A_ID)
    db_session.execute(
        text(
            "INSERT INTO contract_versions "
            "(id, organization_id, contract_id, sequence_number, version_number, amendment_code, "
            "version_kind, version_status, is_current, supersedes_version_id, title, effective_from, "
            "executed_document_id, executed_document_sha256, executed_at) "
            "VALUES (:id, :org, :ctr, 2, 'v2.0', 'AMD-FUT', 'AMENDMENT', 'SCHEDULED', FALSE, :sup, "
            "'Future Effective Amendment', :eff, :doc, :sha, :ts)"
        ),
        {
            "id": v2_future_id,
            "org": ORG_A_ID,
            "ctr": ctr.id,
            "sup": v1_id,
            "eff": future_eff,
            "doc": doc_future.id,
            "sha": doc_future.sha256_digest,
            "ts": datetime.now(timezone.utc),
        },
    )
    db_session.commit()

    # 1. Cannot activate while V1 predecessor is STILL EFFECTIVE / open
    set_rls_org_context(db_session, ORG_A_ID)
    with pytest.raises(DBAPIError) as exc:
        db_session.execute(
            text("SELECT scc_activate_scheduled_contract_version(:org, :ctr, :ver)"),
            {"org": ORG_A_ID, "ctr": ctr.id, "ver": v2_future_id},
        )
    _assert_sqlstate(exc, "55000")
    db_session.rollback()

    # 2. Cannot close effective_to on V1 while leaving it EFFECTIVE (direct SQL blocked too)
    set_rls_org_context(db_session, ORG_A_ID)
    with pytest.raises(DBAPIError) as exc:
        db_session.execute(
            text("UPDATE contract_versions SET effective_to = :e WHERE id = :id"),
            {"e": future_eff, "id": v1_id},
        )
    _assert_sqlstate(exc, "42501")
    db_session.rollback()

    # 3. Supersede V1 with effective_to < effective_from rejected
    set_rls_org_context(db_session, ORG_A_ID)
    with pytest.raises(DBAPIError) as exc:
        db_session.execute(
            text("SELECT scc_supersede_contract_version(:org, :ctr, :ver, :e)"),
            {"org": ORG_A_ID, "ctr": ctr.id, "ver": v1_id, "e": today_org - timedelta(days=120)},
        )
    _assert_sqlstate(exc, "55000")
    db_session.rollback()

    # 4. Coupled V1 supersession at future_eff succeeds; then changing closing date or reopening fails
    set_rls_org_context(db_session, ORG_A_ID)
    db_session.execute(
        text("SELECT scc_supersede_contract_version(:org, :ctr, :ver, :e)"),
        {"org": ORG_A_ID, "ctr": ctr.id, "ver": v1_id, "e": future_eff},
    )
    db_session.commit()

    # Still cannot activate V2 because future_eff > org business date!
    set_rls_org_context(db_session, ORG_A_ID)
    with pytest.raises(DBAPIError) as exc:
        db_session.execute(
            text("SELECT scc_activate_scheduled_contract_version(:org, :ctr, :ver)"),
            {"org": ORG_A_ID, "ctr": ctr.id, "ver": v2_future_id},
        )
    _assert_sqlstate(exc, "55000")
    assert "before effective_from" in str(exc.value).lower()
    db_session.rollback()


# ── 5. SCHEDULED CANCELLATION & CORRECTION LIFECYCLE SCENARIO (SECTION 4) ───


def _resolve_point_in_time_half_open(db: Session, org_id: UUID, contract_id: UUID, ref_date: date):
    """Half-open [effective_from, effective_to) query excluding TERMINATED versions."""
    return db.execute(
        text(
            "SELECT id, sequence_number, version_kind, version_status, price_schedule_snapshot "
            "FROM contract_versions "
            "WHERE organization_id = :org AND contract_id = :ctr "
            "AND version_status IN ('EFFECTIVE', 'SUPERSEDED') "
            "AND effective_from <= :d "
            "AND (effective_to IS NULL OR :d < effective_to) "
            "ORDER BY sequence_number ASC"
        ),
        {"org": org_id, "ctr": contract_id, "d": ref_date},
    ).fetchall()


def test_06_scheduled_cancellation_and_correction_lifecycle_scenario(db_session: Session):
    set_rls_org_context(db_session, ORG_A_ID)
    t_boundary = _org_business_date(db_session, ORG_A_ID)
    t0_start = t_boundary - timedelta(days=60)

    users = db_session.execute(select(User).where(User.organization_id == ORG_A_ID)).scalars().all()
    assert len(users) >= 2
    u1, u2 = users[0], users[1]

    # Step 1: V1 is EFFECTIVE ($412.0000)
    sup, ctr, doc_v1, v1_id = _make_contract_with_v1(
        db_session,
        contract_number="CORR-E2E-01",
        effective_from=t0_start,
        unit_price="412.0000",
    )
    set_rls_org_context(db_session, ORG_A_ID)

    # Amendment & documents for V2 (scheduled) and V3 (correction)
    amd_v2 = ContractAmendment(
        organization_id=ORG_A_ID,
        contract_id=ctr.id,
        target_base_version_id=v1_id,
        amendment_code="AMD-CORR-02",
        proposed_version_number="v2.0",
        amendment_kind="AMENDMENT",
        amendment_state="SCHEDULED",
        title="Scheduled Rate Escalation (+10%)",
        effective_from=t_boundary,
        commercial_delta=Decimal("43000.0000"),
        currency="USD",
        origin_type="MANUAL_FALLBACK",
        submitted_by_id=u1.id,
        executed_by_id=u2.id,
    )
    doc_v2 = Document(
        organization_id=ORG_A_ID,
        supplier_id=sup.id,
        contract_id=ctr.id,
        document_code="DOC-CORR-V2",
        file_name="amd_v2.pdf",
        category="Amendment",
        uploaded_by="Legal",
        document_role="EXECUTED_AMENDMENT",
        sha256_digest="2" * 64,
        storage_key="a/amd_v2.pdf",
    )
    doc_v3 = Document(
        organization_id=ORG_A_ID,
        supplier_id=sup.id,
        contract_id=ctr.id,
        document_code="DOC-CORR-V3",
        file_name="correction_v3.pdf",
        category="Amendment",
        uploaded_by="Legal",
        document_role="EXECUTED_AMENDMENT",
        sha256_digest="3" * 64,
        storage_key="a/correction_v3.pdf",
    )
    db_session.add_all([amd_v2, doc_v2, doc_v3])
    db_session.flush()

    # Step 2: V2 created as SCHEDULED at effective boundary T
    v2_id = uuid4()
    db_session.execute(
        text(
            "INSERT INTO contract_versions "
            "(id, organization_id, contract_id, sequence_number, version_number, amendment_code, "
            "version_kind, version_status, is_current, supersedes_version_id, originating_amendment_id, "
            "title, status, effective_from, currency, total_contract_value_snapshot, "
            "price_schedule_snapshot, snapshot_provenance, executed_document_id, executed_document_sha256, executed_at) "
            "VALUES (:id, :org, :ctr, 2, 'v2.0', 'AMD-CORR-02', 'AMENDMENT', 'SCHEDULED', FALSE, :sup, :amd, "
            "'Scheduled Escalation', 'Executed Active', :t, 'USD', 543000.0000, "
            "'[{\"skuCode\": \"SKU-CNC-01\", \"contractedUnitPrice\": \"455.0000\"}]'::jsonb, "
            "'SOURCE_VERIFIED', :doc, :sha, :ts)"
        ),
        {
            "id": v2_id,
            "org": ORG_A_ID,
            "ctr": ctr.id,
            "sup": v1_id,
            "amd": amd_v2.id,
            "t": t_boundary,
            "doc": doc_v2.id,
            "sha": doc_v2.sha256_digest,
            "ts": datetime.now(timezone.utc),
        },
    )
    db_session.commit()

    # Step 3: V1's interval is closed at T via authorized supersession
    set_rls_org_context(db_session, ORG_A_ID)
    db_session.execute(
        text("SELECT scc_supersede_contract_version(:org, :ctr, :ver, :t)"),
        {"org": ORG_A_ID, "ctr": ctr.id, "ver": v1_id, "t": t_boundary},
    )
    db_session.commit()

    # Step 4: V2 is withdrawn/cancelled before becoming effective -> TERMINATED [T, T)
    set_rls_org_context(db_session, ORG_A_ID)
    db_session.execute(
        text("SELECT scc_terminate_contract_version(:org, :ctr, :ver, :t)"),
        {"org": ORG_A_ID, "ctr": ctr.id, "ver": v2_id, "t": t_boundary},
    )
    amd_v2.amendment_state = "WITHDRAWN"
    amd_v2.decision_reason = "Supplier escalation amendment cancelled prior to effective boundary T"
    db_session.add(
        AuditLog(
            organization_id=ORG_A_ID,
            actor_id=u2.id,
            actor_name=u2.full_name,
            actor_role=u2.role,
            module="Contracts",
            action="WITHDRAW_SCHEDULED_AMENDMENT",
            entity_type="ContractVersion",
            entity_ref=str(v2_id),
            request_id=str(uuid4()),
            before_state={"version_status": "SCHEDULED", "amendment_state": "SCHEDULED"},
            after_state={"version_status": "TERMINATED", "effective_to": str(t_boundary), "amendment_state": "WITHDRAWN"},
        )
    )
    db_session.commit()

    # Step 5: V1 remains closed at T and cannot be reopened or altered
    set_rls_org_context(db_session, ORG_A_ID)
    v1_state = db_session.execute(
        text("SELECT version_status, is_current, effective_from, effective_to FROM contract_versions WHERE id = :id"),
        {"id": v1_id},
    ).one()
    assert v1_state == ("SUPERSEDED", False, t0_start, t_boundary)

    with pytest.raises(DBAPIError) as exc:
        db_session.execute(
            text("SELECT scc_supersede_contract_version(:org, :ctr, :ver, :new_t)"),
            {"org": ORG_A_ID, "ctr": ctr.id, "ver": v1_id, "new_t": t_boundary + timedelta(days=30)},
        )
    _assert_sqlstate(exc, "55000")
    db_session.rollback()

    # Step 6: V2 is TERMINATED [T, T) and cannot activate or resolve
    set_rls_org_context(db_session, ORG_A_ID)
    v2_state = db_session.execute(
        text("SELECT version_status, is_current, effective_from, effective_to FROM contract_versions WHERE id = :id"),
        {"id": v2_id},
    ).one()
    assert v2_state == ("TERMINATED", False, t_boundary, t_boundary)

    with pytest.raises(DBAPIError) as exc:
        db_session.execute(
            text("SELECT scc_activate_scheduled_contract_version(:org, :ctr, :ver)"),
            {"org": ORG_A_ID, "ctr": ctr.id, "ver": v2_id},
        )
    _assert_sqlstate(exc, "55000")
    db_session.rollback()

    # Step 7: Create new immutable CORRECTION version V3 (seq=3, restored snapshot $412.0000, effective_from=T)
    set_rls_org_context(db_session, ORG_A_ID)
    amd_corr = ContractAmendment(
        organization_id=ORG_A_ID,
        contract_id=ctr.id,
        target_base_version_id=v2_id,
        amendment_code="AMD-CORR-03",
        proposed_version_number="v3.0-corr",
        amendment_kind="CORRECTION",
        amendment_state="EXECUTED",
        title="Correction Restoring Base Commercial Schedule",
        effective_from=t_boundary,
        commercial_delta=Decimal("0.0000"),
        currency="USD",
        origin_type="MANUAL_FALLBACK",
        submitted_by_id=u1.id,
        executed_by_id=u2.id,
        executed_at=datetime.now(timezone.utc),
    )
    db_session.add(amd_corr)
    db_session.flush()

    v3_id = uuid4()
    db_session.execute(
        text(
            "INSERT INTO contract_versions "
            "(id, organization_id, contract_id, sequence_number, version_number, amendment_code, "
            "version_kind, version_status, is_current, supersedes_version_id, originating_amendment_id, "
            "title, status, effective_from, effective_to, currency, total_contract_value_snapshot, "
            "price_schedule_snapshot, payment_terms_snapshot, covered_plants_snapshot, sla_terms_snapshot, "
            "snapshot_provenance, record_origin, executed_document_id, executed_document_sha256, executed_at) "
            "VALUES (:id, :org, :ctr, 3, 'v3.0-corr', 'AMD-CORR-03', 'CORRECTION', 'SCHEDULED', FALSE, :sup, :amd, "
            "'Restored Base Terms Correction', 'Executed Active', :t, NULL, 'USD', 500000.0000, "
            "'[{\"skuCode\": \"SKU-CNC-01\", \"contractedUnitPrice\": \"412.0000\"}]'::jsonb, "
            "'Net 45', '[]'::jsonb, '[]'::jsonb, 'SOURCE_VERIFIED', 'MANUAL', :doc, :sha, :ts)"
        ),
        {
            "id": v3_id,
            "org": ORG_A_ID,
            "ctr": ctr.id,
            "sup": v2_id,
            "amd": amd_corr.id,
            "t": t_boundary,
            "doc": doc_v3.id,
            "sha": doc_v3.sha256_digest,
            "ts": amd_corr.executed_at,
        },
    )
    amd_corr.resulting_version_id = v3_id
    db_session.commit()

    # Step 8: Activate V3 as current EFFECTIVE version through authorized lifecycle function
    set_rls_org_context(db_session, ORG_A_ID)
    db_session.execute(
        text("SELECT scc_activate_scheduled_contract_version(:org, :ctr, :ver)"),
        {"org": ORG_A_ID, "ctr": ctr.id, "ver": v3_id},
    )
    amd_corr.amendment_state = "EFFECTIVE"
    db_session.commit()

    # Step 9: Verify preserved lineage, projection, audit trail & point-in-time boundaries
    set_rls_org_context(db_session, ORG_A_ID)
    cur_ver = db_session.execute(
        text("SELECT current_version_id FROM contracts WHERE id = :id"), {"id": ctr.id}
    ).scalar_one()
    assert cur_ver == v3_id

    all_vers = db_session.execute(
        text(
            "SELECT id, sequence_number, version_kind, version_status, is_current, "
            "effective_from, effective_to, supersedes_version_id, snapshot_provenance "
            "FROM contract_versions WHERE contract_id = :ctr ORDER BY sequence_number"
        ),
        {"ctr": ctr.id},
    ).fetchall()
    assert len(all_vers) == 3
    assert all_vers[0] == (v1_id, 1, "BASE", "SUPERSEDED", False, t0_start, t_boundary, None, "SOURCE_VERIFIED")
    assert all_vers[1] == (v2_id, 2, "AMENDMENT", "TERMINATED", False, t_boundary, t_boundary, v1_id, "SOURCE_VERIFIED")
    assert all_vers[2] == (v3_id, 3, "CORRECTION", "EFFECTIVE", True, t_boundary, None, v2_id, "SOURCE_VERIFIED")

    # Point-in-time boundary assertions: immediately before T, at T, and after T
    before_t = _resolve_point_in_time_half_open(db_session, ORG_A_ID, ctr.id, t_boundary - timedelta(days=1))
    assert len(before_t) == 1
    assert before_t[0][0] == v1_id
    assert before_t[0][4][0]["contractedUnitPrice"] == "412.0000"

    at_t = _resolve_point_in_time_half_open(db_session, ORG_A_ID, ctr.id, t_boundary)
    assert len(at_t) == 1
    assert at_t[0][0] == v3_id
    assert at_t[0][2] == "CORRECTION"
    assert at_t[0][4][0]["contractedUnitPrice"] == "412.0000"

    after_t = _resolve_point_in_time_half_open(db_session, ORG_A_ID, ctr.id, t_boundary + timedelta(days=10))
    assert len(after_t) == 1
    assert after_t[0][0] == v3_id

    # Audit log preserved
    audit_cnt = db_session.execute(
        text(
            "SELECT count(*) FROM audit_logs WHERE organization_id = :org AND action = 'WITHDRAW_SCHEDULED_AMENDMENT'"
        ),
        {"org": ORG_A_ID},
    ).scalar_one()
    assert audit_cnt == 1


# ── 6. HISTORICAL ASSURANCE RUNS PRESERVED & MIGRATION 0008 ROUND-TRIP ──────


def test_07_historical_assurance_runs_unchanged_and_0008_roundtrip(pg_engine, db_session: Session):
    set_rls_org_context(db_session, ORG_A_ID)
    runs_before = db_session.execute(
        select(AssuranceRun.id, AssuranceRun.contract_version_id, AssuranceRun.evidence_fingerprint, AssuranceRun.summary)
        .where(AssuranceRun.organization_id == ORG_A_ID)
        .order_by(AssuranceRun.id)
    ).fetchall()
    assert len(runs_before) >= 1
    assert all(r[1] is None for r in runs_before)
    db_session.rollback()

    # Round-trip downgrade 0008 -> 0007 -> upgrade head (0008)
    assert "test" in TEST_DATABASE_URL.lower()
    down = run_alembic_as_admin("downgrade", "0007_contract_versioning")
    assert down.returncode == 0, f"Downgrade 0008->0007 failed:\n{down.stdout}\n{down.stderr}"

    with pg_engine.connect() as conn:
        fn_cnt = conn.execute(
            text("SELECT count(*) FROM pg_proc WHERE proname = 'scc_activate_scheduled_contract_version'")
        ).scalar_one()
        assert fn_cnt == 0

    up = run_alembic_as_admin("upgrade", "head")
    assert up.returncode == 0, f"Re-upgrade 0007->0008 failed:\n{up.stdout}\n{up.stderr}"

    # Verify runs intact & privileges re-hardened
    with pg_engine.connect() as conn:
        conn.execute(text("SELECT set_config('app.current_org_id', :o, true)"), {"o": str(ORG_A_ID)})
        runs_after = conn.execute(
            select(AssuranceRun.id, AssuranceRun.contract_version_id, AssuranceRun.evidence_fingerprint, AssuranceRun.summary)
            .where(AssuranceRun.organization_id == ORG_A_ID)
            .order_by(AssuranceRun.id)
        ).fetchall()
        assert runs_after == runs_before

        app_privs = {
            r[0]
            for r in conn.execute(
                text(
                    "SELECT privilege_type FROM information_schema.table_privileges "
                    "WHERE table_schema = 'public' AND table_name = 'contract_versions' AND grantee = 'scc_app'"
                )
            ).fetchall()
        }
        assert app_privs == {"SELECT", "INSERT"}
