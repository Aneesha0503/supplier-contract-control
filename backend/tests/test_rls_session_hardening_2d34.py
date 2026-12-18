"""Task 2D.3.4 — PostgreSQL QueuePool RLS Transaction-Local Session Hardening Tests.

Uses a real PostgreSQL 16 database and ``QueuePool(pool_size=1, max_overflow=0)``
for deterministic single-connection reuse verification.
"""
from __future__ import annotations

import logging
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import QueuePool

from app.core import database as db_mod
from app.core.database import (
    clear_rls_context,
    create_db_engine,
    get_db,
    rls_org_session,
    set_rls_bypass,
    set_rls_org_context,
)
from app.models.canonical import SourceSystem
from app.models.entities import Supplier
from app.modules.integrations.worker import claim_next_events
from app.seed import ORG_A_ID, ORG_B_ID
from tests.conftest import TEST_DATABASE_URL

_APP_ROOT = Path(__file__).resolve().parent.parent / "app"


def _make_raw_single_conn_pool():
    """Raw engine WITHOUT create_db_engine's pool-reset listener to prove tx-local is primary."""
    eng = create_engine(
        TEST_DATABASE_URL,
        poolclass=QueuePool,
        pool_size=1,
        max_overflow=0,
        future=True,
    )
    return eng, sessionmaker(autocommit=False, autoflush=False, bind=eng)


def _make_hardened_single_conn_pool():
    eng = create_db_engine(
        TEST_DATABASE_URL,
        poolclass=QueuePool,
        pool_size=1,
        max_overflow=0,
    )
    return eng, sessionmaker(autocommit=False, autoflush=False, bind=eng)


def _current_org(session_or_conn) -> str | None:
    return session_or_conn.execute(
        text("SELECT current_setting('app.current_org_id', true)")
    ).scalar_one()


def _current_bypass(session_or_conn) -> str | None:
    return session_or_conn.execute(
        text("SELECT current_setting('app.rls_bypass', true)")
    ).scalar_one()


def test_01_and_02_context_disappears_after_commit_and_rollback():
    """Tests 1 & 2: Transaction-local tenant context disappears on commit AND rollback."""
    eng, SM = _make_raw_single_conn_pool()
    try:
        # Commit path (even without calling clear_rls_context)
        with SM() as s1:
            set_rls_org_context(s1, ORG_A_ID)
            pid1 = s1.execute(text("SELECT pg_backend_pid()")).scalar_one()
            assert _current_org(s1) == str(ORG_A_ID)
            s1.commit()

        with eng.connect() as raw_conn:
            assert raw_conn.execute(text("SELECT pg_backend_pid()")).scalar_one() == pid1
            assert _current_org(raw_conn) in (None, "")
            assert _current_bypass(raw_conn) in (None, "", "off")

        # Rollback path (even without calling clear_rls_context)
        with SM() as s2:
            set_rls_org_context(s2, ORG_B_ID)
            assert _current_org(s2) == str(ORG_B_ID)
            s2.rollback()

        with eng.connect() as raw_conn:
            assert raw_conn.execute(text("SELECT pg_backend_pid()")).scalar_one() == pid1
            assert _current_org(raw_conn) in (None, "")
            assert _current_bypass(raw_conn) in (None, "", "off")
    finally:
        eng.dispose()


def test_03_subsequent_transaction_reestablishes_tenant_context_and_respects_clear():
    """Test 3: Same session re-establishes context via after_begin until clear_rls_context."""
    eng, SM = _make_raw_single_conn_pool()
    try:
        with SM() as s:
            set_rls_org_context(s, ORG_A_ID)
            assert _current_org(s) == str(ORG_A_ID)
            s.commit()

            # Subsequent transaction on same session automatically re-binds ORG_A_ID
            assert _current_org(s) == str(ORG_A_ID)
            s.rollback()

            # Subsequent transaction after rollback also re-binds ORG_A_ID
            assert _current_org(s) == str(ORG_A_ID)
            s.commit()

            # Explicit switch to ORG_B_ID updates subsequent transactions
            set_rls_org_context(s, ORG_B_ID)
            assert _current_org(s) == str(ORG_B_ID)
            s.commit()
            assert _current_org(s) == str(ORG_B_ID)

            # clear_rls_context removes session binding so next transaction is empty
            clear_rls_context(s)
            assert _current_org(s) in (None, "")
            s.commit()
            assert _current_org(s) in (None, "")
    finally:
        eng.dispose()


def test_04_pooled_connection_reused_by_another_tenant_cannot_retain_context(db_session: Session):
    """Test 4: Reused single pooled connection never retains previous tenant's context."""
    eng, SM = _make_raw_single_conn_pool()
    try:
        with SM() as s_a:
            set_rls_org_context(s_a, ORG_A_ID)
            pid_a = s_a.execute(text("SELECT pg_backend_pid()")).scalar_one()
            sup_a = s_a.execute(select(Supplier)).scalars().all()
            assert len(sup_a) > 0
            assert all(r.organization_id == ORG_A_ID for r in sup_a)
            # Intentionally close without commit or clear_rls_context

        with SM() as s_unscoped:
            assert s_unscoped.execute(text("SELECT pg_backend_pid()")).scalar_one() == pid_a
            assert _current_org(s_unscoped) in (None, "")
            assert s_unscoped.execute(select(Supplier)).scalars().all() == []

        with SM() as s_b:
            set_rls_org_context(s_b, ORG_B_ID)
            sup_b = s_b.execute(select(Supplier)).scalars().all()
            assert all(r.organization_id == ORG_B_ID for r in sup_b)
    finally:
        eng.dispose()


def test_05_uncaught_integrity_error_in_get_db_does_not_leak_and_preserves_exception(
    db_session: Session,
):
    """Test 5: Uncaught IntegrityError inside get_db() does not leak tenant context."""
    eng, SM = _make_hardened_single_conn_pool()
    try:
        code = f"DUP-SRC-{uuid4().hex[:8]}"
        with SM() as seed_s:
            set_rls_org_context(seed_s, ORG_A_ID)
            seed_s.add(
                SourceSystem(
                    organization_id=ORG_A_ID,
                    system_code=code,
                    name="Duplicate Test Source",
                    domain_type="ERP",
                    vendor_type="SAP",
                    integration_mode="SIMULATED",
                    is_simulated=True,
                )
            )
            seed_s.commit()

        with patch.object(db_mod, "SessionLocal", SM):
            gen = get_db()
            req_db = next(gen)
            set_rls_org_context(req_db, ORG_A_ID)
            pid = req_db.execute(text("SELECT pg_backend_pid()")).scalar_one()
            req_db.add(
                SourceSystem(
                    organization_id=ORG_A_ID,
                    system_code=code,
                    name="Duplicate Test Source 2",
                    domain_type="ERP",
                    vendor_type="SAP",
                    integration_mode="SIMULATED",
                    is_simulated=True,
                )
            )
            with pytest.raises(IntegrityError):
                try:
                    req_db.flush()
                except IntegrityError as exc:
                    gen.throw(exc)

        with SM() as next_s:
            assert next_s.execute(text("SELECT pg_backend_pid()")).scalar_one() == pid
            assert _current_org(next_s) in (None, "")
            assert _current_bypass(next_s) in (None, "", "off")
            assert next_s.execute(select(Supplier)).scalars().all() == []
    finally:
        eng.dispose()


def test_06_failed_transaction_cleanup_and_healthy_tx_preservation(caplog, db_session: Session):
    """Test 6: clear_rls_context handles failed tx, invalidates on rollback failure, keeps healthy tx."""
    eng, SM = _make_raw_single_conn_pool()
    try:
        # 6a. Healthy active transaction is NOT rolled back by clear_rls_context
        with SM() as s_ok:
            set_rls_org_context(s_ok, ORG_A_ID)
            code_ok = f"OK-SRC-{uuid4().hex[:8]}"
            s_ok.add(
                SourceSystem(
                    organization_id=ORG_A_ID,
                    system_code=code_ok,
                    name="Healthy TX Source",
                    domain_type="ERP",
                    vendor_type="SAP",
                    integration_mode="SIMULATED",
                    is_simulated=True,
                )
            )
            s_ok.flush()
            clear_rls_context(s_ok)
            assert s_ok.in_transaction()
            assert _current_org(s_ok) in (None, "")
            # Re-bind and commit to prove the flushed row survived clear_rls_context
            set_rls_org_context(s_ok, ORG_A_ID)
            s_ok.commit()

        # 6b. Raw DBAPI/SQL failure (SELECT 1/0) leaves PG in InFailedSqlTransaction while
        # Session.is_active remains True; clear_rls_context detects and rolls back cleanly.
        with SM() as s_bad:
            set_rls_org_context(s_bad, ORG_A_ID)
            with pytest.raises(Exception):
                s_bad.execute(text("SELECT 1 / 0"))
            with caplog.at_level(logging.WARNING, logger="scc.core.database"):
                clear_rls_context(s_bad)
            assert any("rls.clear_context_failed" in r.message for r in caplog.records)
            assert s_bad.is_active
            assert not s_bad.in_transaction()
            assert _current_org(s_bad) in (None, "")

        # 6c. Failed ORM flush flips Session.is_active=False; clear_rls_context rolls back cleanly.
        with SM() as s_inactive:
            set_rls_org_context(s_inactive, ORG_A_ID)
            s_inactive.add(
                SourceSystem(
                    organization_id=ORG_A_ID,
                    system_code=code_ok,
                    name="Duplicate To Force Inactive",
                    domain_type="ERP",
                    vendor_type="SAP",
                    integration_mode="SIMULATED",
                    is_simulated=True,
                )
            )
            with pytest.raises(IntegrityError):
                s_inactive.flush()
            assert not s_inactive.is_active
            clear_rls_context(s_inactive)
            assert s_inactive.is_active
            assert not s_inactive.in_transaction()
            assert _current_org(s_inactive) in (None, "")

        # 6d. If rollback itself fails during exception unwinding, connection is invalidated and
        # the original application exception is preserved (not masked).
        with SM() as s_broken:
            set_rls_org_context(s_broken, ORG_A_ID)
            s_broken.execute(text("SELECT 1"))
            with (
                caplog.at_level(logging.ERROR, logger="scc.core.database"),
                patch.object(s_broken, "execute", side_effect=RuntimeError("dbapi boom")),
                patch.object(s_broken, "rollback", side_effect=RuntimeError("rollback boom")),
                patch.object(s_broken, "invalidate", wraps=s_broken.invalidate) as inv_spy,
            ):
                with pytest.raises(ValueError, match="original app error"):
                    try:
                        raise ValueError("original app error")
                    finally:
                        clear_rls_context(s_broken)
                assert inv_spy.call_count == 1
                assert any("rls.rollback_failed" in r.message for r in caplog.records)
    finally:
        eng.dispose()


def test_07_background_worker_session_helper_and_refresh_sites(db_session: Session):
    """Test 7: rls_org_session establishes/clears context cleanly; worker queries stay isolated."""
    eng, SM = _make_hardened_single_conn_pool()
    try:
        with rls_org_session(ORG_A_ID, session_factory=SM) as worker_db:
            assert _current_org(worker_db) == str(ORG_A_ID)
            claimed = claim_next_events(worker_db, organization_id=ORG_A_ID, max_events=5)
            assert isinstance(claimed, list)

        with SM() as check_s:
            assert _current_org(check_s) in (None, "")

        # Exception inside worker context manager rolls back and clears
        with pytest.raises(RuntimeError, match="worker crash"):
            with rls_org_session(ORG_B_ID, session_factory=SM) as worker_db:
                assert _current_org(worker_db) == str(ORG_B_ID)
                raise RuntimeError("worker crash")

        with SM() as check_s:
            assert _current_org(check_s) in (None, "")
            assert _current_bypass(check_s) in (None, "", "off")
    finally:
        eng.dispose()


def test_08_nested_savepoints_preserve_transaction_local_behavior():
    """Test 8: Nested savepoints inherit outer tenant context and revert inner changes on rollback."""
    eng, SM = _make_raw_single_conn_pool()
    try:
        with SM() as s:
            set_rls_org_context(s, ORG_A_ID)
            assert _current_org(s) == str(ORG_A_ID)

            with pytest.raises(RuntimeError):
                with s.begin_nested():
                    # Savepoint inherits outer ORG_A_ID
                    assert _current_org(s) == str(ORG_A_ID)
                    # Temporarily switch GUC inside savepoint via set_config(..., true)
                    s.execute(
                        text("SELECT set_config('app.current_org_id', :oid, true)"),
                        {"oid": str(ORG_B_ID)},
                    )
                    assert _current_org(s) == str(ORG_B_ID)
                    raise RuntimeError("abort savepoint")

            # PostgreSQL reverts transaction-local GUC to outer ORG_A_ID on savepoint rollback
            assert _current_org(s) == str(ORG_A_ID)
            s.commit()

        with SM() as s2:
            assert _current_org(s2) in (None, "")
    finally:
        eng.dispose()


def test_09_rls_bypass_is_single_transaction_and_restricted():
    """Test 9: set_rls_bypass never survives commit/rollback and has strictly bounded callers."""
    eng, SM = _make_raw_single_conn_pool()
    try:
        with SM() as s:
            set_rls_org_context(s, ORG_A_ID)
            set_rls_bypass(s, True)
            assert _current_bypass(s) == "on"
            s.commit()

            # After commit, bypass MUST be off (not re-applied by after_begin!)
            assert _current_bypass(s) in (None, "", "off")
            assert _current_org(s) == str(ORG_A_ID)

            set_rls_bypass(s, True)
            assert _current_bypass(s) == "on"
            s.rollback()
            assert _current_bypass(s) in (None, "", "off")
    finally:
        eng.dispose()

    # Static check: no session-level set_config(..., false) in backend/app/
    for py_file in _APP_ROOT.rglob("*.py"):
        src = py_file.read_text(encoding="utf-8")
        assert "set_config(" not in src or ", false)" not in src, (
            f"Found session-level set_config(..., false) in {py_file}"
        )

    # Static check: set_rls_bypass calls are strictly limited to authorized modules
    allowed_bypass_files = {
        _APP_ROOT / "core" / "database.py",
        _APP_ROOT / "core" / "security.py",
        _APP_ROOT / "api" / "v1" / "auth.py",
        _APP_ROOT / "seed.py",
    }
    for py_file in _APP_ROOT.rglob("*.py"):
        if py_file in allowed_bypass_files:
            continue
        src = py_file.read_text(encoding="utf-8")
        assert "set_rls_bypass(" not in src, (
            f"Unauthorized set_rls_bypass call found in {py_file}"
        )


def test_10_cross_tenant_isolation_and_pool_reset_defense_in_depth(db_session: Session):
    """Test 10: Pool reset clears stray session-level GUCs while preserving session settings."""
    eng, SM = _make_hardened_single_conn_pool()
    assert eng.pool._reset_on_return is not None
    try:
        with SM() as s1:
            pid = s1.execute(text("SELECT pg_backend_pid()")).scalar_one()
            # Simulate a rogue caller executing session-level set_config(..., false) directly
            s1.execute(
                text("SELECT set_config('app.current_org_id', :oid, false)"),
                {"oid": str(ORG_A_ID)},
            )
            s1.execute(text("SELECT set_config('app.rls_bypass', 'on', false)"))
            s1.commit()

        # Hardened engine's pool `reset` listener clears both GUCs on return
        with SM() as s2:
            assert s2.execute(text("SELECT pg_backend_pid()")).scalar_one() == pid
            assert _current_org(s2) in (None, "")
            assert _current_bypass(s2) in (None, "", "off")
            # Cross-tenant query returns zero rows when unscoped
            assert s2.execute(select(Supplier)).scalars().all() == []
            # Session parameter like TimeZone remains intact (not wiped by DISCARD ALL)
            tz = s2.execute(text("SHOW TimeZone")).scalar_one()
            assert tz is not None and len(tz) > 0
    finally:
        eng.dispose()
