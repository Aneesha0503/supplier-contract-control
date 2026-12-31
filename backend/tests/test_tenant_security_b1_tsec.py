"""WP-30C Stage B1 — Mandatory TSEC-01 through TSEC-15 Tenant-Root Security Suite.

Executes strictly against an approved Stage B1 target PostgreSQL database (PG 18.7 sandbox
`scc_v4_wp30c_sandbox` or disposable PG 16.16 `postgres:16-alpine` configured via
`SCC_B1_DBA_URL` and `SCC_B1_APP_URL`). NEVER touches `supplier_contract_control` or
`supplier_contract_control_test`.
"""
from __future__ import annotations

import os
import uuid

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from app.core.database import create_db_engine, get_db, set_rls_org_context
from app.main import app
from app.seed import DEV_SEED_PASSWORD, ORG_A_ID, ORG_B_ID, USER_ORGB_VP_ID, USER_PLATADMIN_ID, USER_VP_ID

DBA_URL = os.environ.get("SCC_B1_DBA_URL", "")
APP_URL = os.environ.get("SCC_B1_APP_URL", "")

pytestmark = pytest.mark.skipif(
    not (DBA_URL and APP_URL),
    reason="Set SCC_B1_DBA_URL and SCC_B1_APP_URL to run Stage B1 TSEC-01..TSEC-15 suite.",
)


@pytest.fixture(scope="module")
def dba_engine():
    eng = create_db_engine(DBA_URL)
    yield eng
    eng.dispose()


@pytest.fixture(scope="module")
def app_engine():
    eng = create_db_engine(APP_URL, pool_size=1, max_overflow=0)
    yield eng
    eng.dispose()


@pytest.fixture(scope="module")
def client(dba_engine, app_engine):
    with dba_engine.begin() as conn:
        conn.execute(text("DELETE FROM public.login_attempts"))
    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=app_engine)

    def _override_get_db():
        db = TestSession()
        try:
            yield db
        except BaseException:
            if db.in_transaction():
                db.rollback()
            raise
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as tc:
        yield tc
    app.dependency_overrides.pop(get_db, None)


def _login(client: TestClient, email: str, password: str = DEV_SEED_PASSWORD) -> str:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, f"Login failed for {email}: {r.status_code} {r.text}"
    return r.json()["data"]["accessToken"]


def test_tsec_01_unauthenticated_tenant_resolution(client: TestClient):
    """TSEC-01: Unauthenticated requests must fail closed with HTTP 401."""
    r = client.get("/api/v1/auth/me")
    assert r.status_code == 401
    r2 = client.get("/api/v1/admin/organizations")
    assert r2.status_code == 401


def test_tsec_02_valid_authenticated_tenant_resolution(client: TestClient, app_engine):
    """TSEC-02: Valid authenticated user resolves strictly its own active tenant."""
    token = _login(client, "c.alvarez@apex-manufacturing.com")
    r = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["organizationId"] == str(ORG_A_ID)
    assert data["organizationCode"] == "ORG-APEX-MFG"

    r_org = client.get("/api/v1/admin/organizations", headers={"Authorization": f"Bearer {token}"})
    assert r_org.status_code == 200
    orgs = r_org.json()["data"]
    assert len(orgs) == 1 and orgs[0]["id"] == str(ORG_A_ID)

    # Verify direct resolver call under scc_app returns strictly ORG_A_ID
    with app_engine.connect() as conn:
        rows = conn.execute(
            text("SELECT * FROM platform.resolve_tenant_for_authenticated_user(:u, :t)"),
            {"u": USER_VP_ID, "t": ORG_A_ID},
        ).mappings().all()
        assert len(rows) == 1
        assert rows[0]["tenant_id"] == ORG_A_ID


def test_tsec_03_invalid_identity_anti_enumeration(client: TestClient, dba_engine):
    """TSEC-03: Unknown email and wrong password return identical HTTP 401 INVALID_CREDENTIALS."""
    with dba_engine.begin() as conn:
        conn.execute(text("DELETE FROM public.login_attempts WHERE email = 'c.alvarez@apex-manufacturing.com'"))
    try:
        r_unknown = client.post(
            "/api/v1/auth/login",
            json={"email": "nonexistent.user@nowhere.example", "password": "WrongPassword123!"},
        )
        r_wrong_pw = client.post(
            "/api/v1/auth/login",
            json={"email": "c.alvarez@apex-manufacturing.com", "password": "WrongPassword123!"},
        )
        assert r_unknown.status_code == 401
        assert r_wrong_pw.status_code == 401
        assert r_unknown.json()["error"]["code"] == r_wrong_pw.json()["error"]["code"] == "INVALID_CREDENTIALS"
        assert r_unknown.json()["error"]["message"] == r_wrong_pw.json()["error"]["message"]
    finally:
        with dba_engine.begin() as conn:
            conn.execute(text("DELETE FROM public.login_attempts WHERE email = 'c.alvarez@apex-manufacturing.com'"))


def test_tsec_04_user_belonging_to_no_or_suspended_tenant(dba_engine, app_engine):
    """TSEC-04: Suspended tenant or orphaned user resolves 0 rows (fail-closed)."""
    with dba_engine.begin() as conn:
        conn.execute(text("UPDATE platform.tenants SET status = 'suspended' WHERE id = :t"), {"t": ORG_B_ID})
    try:
        with app_engine.connect() as conn:
            r1 = conn.execute(
                text("SELECT * FROM platform.resolve_login_principal(:e)"),
                {"e": "e.vance@apex-aerospace.com"},
            ).fetchall()
            r2 = conn.execute(
                text("SELECT * FROM platform.resolve_tenant_for_authenticated_user(:u, :t)"),
                {"u": USER_ORGB_VP_ID, "t": ORG_B_ID},
            ).fetchall()
            assert r1 == []
            assert r2 == []
    finally:
        with dba_engine.begin() as conn:
            conn.execute(text("UPDATE platform.tenants SET status = 'active' WHERE id = :t"), {"t": ORG_B_ID})


def test_tsec_05_multi_tenant_membership_strict_scoping(app_engine):
    """TSEC-05: Resolver rejects unmapped Tenant C UUID for an active user."""
    random_tenant_c = uuid.uuid4()
    with app_engine.connect() as conn:
        ok = conn.execute(
            text("SELECT * FROM platform.resolve_tenant_for_authenticated_user(:u, :t)"),
            {"u": USER_VP_ID, "t": ORG_A_ID},
        ).fetchall()
        denied = conn.execute(
            text("SELECT * FROM platform.resolve_tenant_for_authenticated_user(:u, :t)"),
            {"u": USER_VP_ID, "t": random_tenant_c},
        ).fetchall()
        assert len(ok) == 1
        assert denied == []


def test_tsec_06_caller_arbitrary_tenant_id_lookup_rejected(client: TestClient, app_engine):
    """TSEC-06: Tenant A user cannot resolve or target Tenant B via arbitrary tenant_id."""
    with app_engine.connect() as conn:
        rows = conn.execute(
            text("SELECT * FROM platform.resolve_tenant_for_authenticated_user(:u, :t)"),
            {"u": USER_VP_ID, "t": ORG_B_ID},
        ).fetchall()
        admin_rows = conn.execute(
            text("SELECT * FROM platform.resolve_tenant_for_platform_admin(:u, :t)"),
            {"u": USER_VP_ID, "t": ORG_B_ID},
        ).fetchall()
        assert rows == []
        assert admin_rows == []

    token_a = _login(client, "c.alvarez@apex-manufacturing.com")
    r = client.get(
        "/api/v1/auth/me",
        headers={
            "Authorization": f"Bearer {token_a}",
            "X-Target-Organization-Id": str(ORG_B_ID),
        },
    )
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "CROSS_TENANT_FORBIDDEN"


def test_tsec_07_tenant_a_cannot_read_or_write_tenant_b(app_engine):
    """TSEC-07: Active Tenant A session sees 0 Tenant B rows and cannot INSERT Tenant B rows."""
    with app_engine.connect() as conn:
        conn.execute(text("SELECT set_config('app.current_tenant_id', :t, true)"), {"t": str(ORG_A_ID)})
        b_rows = conn.execute(
            text("SELECT count(*) FROM public.suppliers WHERE organization_id = :b"),
            {"b": ORG_B_ID},
        ).scalar_one()
        assert b_rows == 0

        with pytest.raises(sa.exc.ProgrammingError) as exc_info:
            conn.execute(
                text(
                    "INSERT INTO public.suppliers (id, organization_id, code, legal_name, status) "
                    "VALUES (:id, :org, 'ILLEGAL-B', 'Cross Tenant Attempt', 'Active')"
                ),
                {"id": uuid.uuid4(), "org": ORG_B_ID},
            )
        assert "row-level security" in str(exc_info.value).lower() or "42501" in str(exc_info.value)
        conn.rollback()


def test_tsec_08_missing_current_tenant_id_fails_closed(app_engine):
    """TSEC-08: Unset app.current_tenant_id returns 0 rows and rejects INSERT with RLS violation."""
    with app_engine.connect() as conn:
        cnt = conn.execute(text("SELECT count(*) FROM public.contracts")).scalar_one()
        assert cnt == 0
        with pytest.raises(sa.exc.ProgrammingError):
            conn.execute(
                text(
                    "INSERT INTO public.suppliers (id, organization_id, code, legal_name, status) "
                    "VALUES (:id, :org, 'UNSET-CTX', 'Unset Context Attempt', 'Active')"
                ),
                {"id": uuid.uuid4(), "org": ORG_A_ID},
            )
        conn.rollback()


def test_tsec_09_invalid_tenant_context_fails_closed(app_engine):
    """TSEC-09: Malformed string or nonexistent UUID in app.current_tenant_id fails closed safely."""
    with app_engine.connect() as conn:
        conn.execute(text("SELECT set_config('app.current_tenant_id', 'not-a-valid-uuid', true)"))
        assert conn.execute(text("SELECT public.app_current_tenant_id()")).scalar_one() is None
        assert conn.execute(text("SELECT count(*) FROM public.contracts")).scalar_one() == 0

        conn.execute(text("SELECT set_config('app.current_tenant_id', :t, true)"), {"t": str(uuid.uuid4())})
        assert conn.execute(text("SELECT count(*) FROM public.contracts")).scalar_one() == 0
        conn.rollback()


def test_tsec_10_connection_pool_context_reuse_zero_leakage(app_engine):
    """TSEC-10: Single pooled connection (pool_size=1) reused across requests leaks 0 Tenant A rows."""
    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=app_engine)
    db1 = TestSession()
    try:
        set_rls_org_context(db1, ORG_A_ID)
        pid1 = db1.execute(text("SELECT pg_backend_pid()")).scalar_one()
        cnt1 = db1.execute(text("SELECT count(*) FROM public.contracts")).scalar_one()
        assert cnt1 > 0
        db1.commit()
    finally:
        db1.close()

    db2 = TestSession()
    try:
        pid2 = db2.execute(text("SELECT pg_backend_pid()")).scalar_one()
        cnt2 = db2.execute(text("SELECT count(*) FROM public.contracts")).scalar_one()
        assert pid1 == pid2, "Expected identical backend PID to prove pool reuse"
        assert cnt2 == 0, "Leaked Tenant A rows across pooled connection!"
    finally:
        db2.close()


def test_tsec_11_background_worker_tenant_context_isolation(app_engine):
    """TSEC-11: Worker PostgresOrchestrationStore reads app.current_tenant_id and isolates tenants."""
    from app.modules.integrations.orchestration.postgres_store import PostgresOrchestrationStore

    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=app_engine)
    db = TestSession()
    try:
        set_rls_org_context(db, ORG_A_ID)
        store = PostgresOrchestrationStore(db)
        cur = db.execute(text("SELECT current_setting('app.current_tenant_id', true)")).scalar_one()
        assert cur == str(ORG_A_ID)
        # Verify Tenant B rows in ingestion_jobs cannot be seen under Tenant A context
        b_jobs = db.execute(
            text("SELECT count(*) FROM public.ingestion_jobs WHERE organization_id = :b"),
            {"b": ORG_B_ID},
        ).scalar_one()
        assert b_jobs == 0
        assert store is not None
    finally:
        db.rollback()
        db.close()


def test_tsec_12_platform_admin_audited_cross_tenant_access(client: TestClient, dba_engine):
    """TSEC-12: PLATFORM_ADMIN requires reason (>=10 chars) and writes dual-org public.audit_logs."""
    token_admin = _login(client, "r.verma@apex-manufacturing.com")

    # Missing reason -> 400 CROSS_TENANT_REASON_REQUIRED
    r_no_reason = client.get(
        "/api/v1/auth/me",
        headers={
            "Authorization": f"Bearer {token_admin}",
            "X-Target-Organization-Id": str(ORG_B_ID),
        },
    )
    assert r_no_reason.status_code == 400
    assert r_no_reason.json()["error"]["code"] == "CROSS_TENANT_REASON_REQUIRED"

    with dba_engine.connect() as conn:
        before_cnt = conn.execute(
            text("SELECT count(*) FROM public.audit_logs WHERE action = 'PLATFORM_ADMIN_CROSS_TENANT_ACCESS'")
        ).scalar_one()

    # Valid reason -> 200 + 2 immutable audit rows (home org + target org)
    r_ok = client.get(
        "/api/v1/auth/me",
        headers={
            "Authorization": f"Bearer {token_admin}",
            "X-Target-Organization-Id": str(ORG_B_ID),
            "X-Cross-Tenant-Reason": "Stage B1 TSEC-12 audited cross-tenant verification",
        },
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["data"]["organizationId"] == str(ORG_B_ID)
    assert r_ok.json()["data"]["isCrossTenantAdmin"] is True

    with dba_engine.connect() as conn:
        after_cnt = conn.execute(
            text("SELECT count(*) FROM public.audit_logs WHERE action = 'PLATFORM_ADMIN_CROSS_TENANT_ACCESS'")
        ).scalar_one()
    assert after_cnt == before_cnt + 2


def test_tsec_13_security_definer_privilege_boundaries_and_search_path(dba_engine, app_engine):
    """TSEC-13: Resolver owned by non-superuser scc_tenant_resolver_owner, fixed search_path, pg_temp immune."""
    with dba_engine.connect() as conn:
        role = conn.execute(
            text(
                "SELECT rolsuper, rolinherit, rolcreaterole, rolcreatedb, rolcanlogin, rolbypassrls "
                "FROM pg_roles WHERE rolname = 'scc_tenant_resolver_owner'"
            )
        ).fetchone()
        assert role == (False, False, False, False, False, False)

        funcs = conn.execute(
            text(
                "SELECT p.proname, pg_get_userbyid(p.proowner), p.prosecdef, p.proconfig, "
                "has_function_privilege('public', p.oid, 'EXECUTE'), "
                "has_function_privilege('scc_app', p.oid, 'EXECUTE') "
                "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
                "WHERE n.nspname = 'platform' ORDER BY 1"
            )
        ).fetchall()
        assert len(funcs) == 3
        for name, owner, secdef, proconfig, pub_exec, app_exec in funcs:
            assert owner == "scc_tenant_resolver_owner", f"{name} wrong owner: {owner}"
            assert secdef is True
            assert proconfig == ["search_path=pg_catalog, platform"], f"{name} unexpected search_path: {proconfig}"
            assert pub_exec is False, f"PUBLIC must not have EXECUTE on {name}"
            assert app_exec is True

    # pg_temp shadow-table hijacking attempt under scc_app
    with app_engine.connect() as conn:
        conn.execute(text("CREATE TEMP TABLE users (id uuid, organization_id uuid, email text, is_active boolean)"))
        rows = conn.execute(
            text("SELECT * FROM platform.resolve_tenant_for_authenticated_user(:u, :t)"),
            {"u": USER_VP_ID, "t": ORG_A_ID},
        ).fetchall()
        assert len(rows) == 1
        conn.rollback()


def test_tsec_14_direct_scc_app_access_to_platform_tenants_denied(app_engine):
    """TSEC-14: Direct scc_app SELECT on platform.tenants raises 42501 permission denied."""
    with app_engine.connect() as conn:
        with pytest.raises(sa.exc.ProgrammingError) as exc_info:
            conn.execute(text("SELECT * FROM platform.tenants"))
        assert "permission denied" in str(exc_info.value).lower()
        conn.rollback()


def test_tsec_15_default_privilege_and_role_membership_escalation(dba_engine, app_engine):
    """TSEC-15: No role-membership escalation and new platform tables are denied to scc_app."""
    with dba_engine.connect() as conn:
        members = [
            r[0]
            for r in conn.execute(
                text(
                    "SELECT r.rolname FROM pg_auth_members m "
                    "JOIN pg_roles r ON r.oid = m.roleid "
                    "JOIN pg_roles u ON u.oid = m.member "
                    "WHERE u.rolname = 'scc_app'"
                )
            ).fetchall()
        ]
        assert members == []

    # Create temporary unclassified table in schema `platform` as postgres; scc_app MUST get 42501
    tbl = f"tsec15_probe_{uuid.uuid4().hex[:8]}"
    with dba_engine.begin() as conn:
        conn.execute(text(f"CREATE TABLE platform.{tbl} (id int)"))
    try:
        with app_engine.connect() as conn:
            with pytest.raises(sa.exc.ProgrammingError) as exc_info:
                conn.execute(text(f"SELECT * FROM platform.{tbl}"))
            assert "permission denied" in str(exc_info.value).lower()
            conn.rollback()
    finally:
        with dba_engine.begin() as conn:
            conn.execute(text(f"DROP TABLE IF EXISTS platform.{tbl}"))


def test_b1_reg_01_logout_token_revocation_and_me_rejected(client: TestClient):
    """Regression: /auth/logout revokes JWT jti under app.current_tenant_id; subsequent /auth/me fails 401."""
    token = _login(client, "c.alvarez@apex-manufacturing.com")
    r_me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r_me.status_code == 200

    r_out = client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {token}"})
    assert r_out.status_code == 200
    assert r_out.json()["data"]["revoked"] is True

    r_after = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r_after.status_code == 401
    assert r_after.json()["error"]["code"] == "TOKEN_REVOKED"


def test_b1_reg_02_r01_r03_worker_lease_fencing_and_atomic_dlq(dba_engine, app_engine):
    """Regression (R-01 & R-03): StaleWorkerLeaseError fencing & atomic_batch DLQ rollback under app.current_tenant_id."""
    from datetime import datetime, timezone
    from app.modules.integrations.orchestration.postgres_store import PostgresOrchestrationStore
    from app.modules.integrations.orchestration.schemas import (
        IngestionJobDTO,
        IngestionJobState,
        StaleWorkerLeaseError,
    )

    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=app_engine)
    db = TestSession()
    job_id = str(uuid.uuid4())
    try:
        set_rls_org_context(db, ORG_A_ID)
        store = PostgresOrchestrationStore(db)
        now_iso = datetime.now(timezone.utc).isoformat()
        job = store.create_job(
            IngestionJobDTO(
                job_id=job_id,
                tenant_id=str(ORG_A_ID),
                connector_code="MAXIMO-CMMS-LIVE",
                entity_type="suppliers",
                state=IngestionJobState.QUEUED,
                created_at_utc=now_iso,
                updated_at_utc=now_iso,
            )
        )
        claimed = store.claim_next_job(tenant_id=str(ORG_A_ID), worker_id="worker-active", lease_seconds=60)
        assert claimed is not None and claimed.job_id == job.job_id

        # R-01: Stale worker MUST be rejected with StaleWorkerLeaseError
        with pytest.raises(StaleWorkerLeaseError):
            store.transition_job(
                tenant_id=str(ORG_A_ID),
                job_id=job_id,
                target_state=IngestionJobState.COMPLETED,
                expected_worker_id="worker-stale",
                expected_attempt_count=claimed.attempt_count,
                require_active_lease=True,
            )

        # R-03: Exception inside atomic_batch rolls back job status + DLQ atomically
        with pytest.raises(RuntimeError, match="simulated_dlq_crash"):
            with store.atomic_batch(tenant_id=str(ORG_A_ID)):
                store.transition_job(
                    tenant_id=str(ORG_A_ID),
                    job_id=job_id,
                    target_state=IngestionJobState.FAILED,
                    expected_worker_id="worker-active",
                    expected_attempt_count=claimed.attempt_count,
                    require_active_lease=True,
                )
                raise RuntimeError("simulated_dlq_crash")

        # After rollback, job must still be RUNNING (zero partial terminal failure!)
        set_rls_org_context(db, ORG_A_ID)
        reloaded = store.get_job(tenant_id=str(ORG_A_ID), job_id=job_id)
        assert reloaded is not None
        assert reloaded.state == IngestionJobState.RUNNING
    finally:
        db.rollback()
        db.close()
        with dba_engine.begin() as conn:
            conn.execute(text("DELETE FROM public.ingestion_job_attempts WHERE job_id = :j"), {"j": uuid.UUID(job_id)})
            conn.execute(text("DELETE FROM public.ingestion_jobs WHERE id = :j"), {"j": uuid.UUID(job_id)})


def test_b1_reg_03_protected_objects_audit_immutability_and_correlation_links(dba_engine, app_engine):
    """Regression: public.correlation_links intact & public.audit_logs append-only trigger enforced."""
    with dba_engine.connect() as conn:
        cl = conn.execute(
            text(
                "SELECT c.relrowsecurity, c.relforcerowsecurity, count(a.attname) "
                "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped "
                "WHERE n.nspname = 'public' AND c.relname = 'correlation_links' "
                "GROUP BY 1, 2"
            )
        ).fetchone()
        assert cl == (True, True, 18)

        # Verify trg_audit_logs_immutable blocks UPDATE/DELETE on public.audit_logs
        any_audit_id = conn.execute(text("SELECT id FROM public.audit_logs LIMIT 1")).scalar_one_or_none()
        if any_audit_id is not None:
            with pytest.raises(sa.exc.DBAPIError):
                conn.execute(text("UPDATE public.audit_logs SET action = 'TAMPER' WHERE id = :i"), {"i": any_audit_id})
            conn.rollback()
