"""Automated verification for Phase 1, Task 3:
UI-Driven Integration Hub & Source Connection Management (Connection Only — Zero Ingestion).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select

from app.core.database import set_rls_org_context
from app.core.schemas import ApiException
from app.models.canonical import IngestionEvent, PurchaseOrder
from app.models.entities import AuditLog
from app.modules.integrations.connection_crypto import decrypt_secret, encrypt_secret
from app.modules.integrations.connection_service import validate_connection_endpoint
from app.seed import ORG_A_ID
from tests.conftest import auth_headers

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from sources.apex_erp.app.main import create_app as create_apex_erp_app  # noqa: E402
from sources.apex_erp.app.seed import seed_apex_erp  # noqa: E402
from sources.shared.config import SourceSettings  # noqa: E402


def test_01_server_side_encryption_is_tenant_bound_and_tamper_evident() -> None:
    org_a = uuid4()
    org_b = uuid4()
    secret = "super-secret-apex-erp-key-991"

    env = encrypt_secret(secret, organization_id=org_a, system_code="APEX_ERP")
    assert secret not in json.dumps(env)
    assert decrypt_secret(env, organization_id=org_a, system_code="APEX_ERP") == secret

    # Cross-tenant or cross-source decryption must fail MAC verification
    with pytest.raises(ValueError):
        decrypt_secret(env, organization_id=org_b, system_code="APEX_ERP")
    with pytest.raises(ValueError):
        decrypt_secret(env, organization_id=org_a, system_code="APEX_DMS")


def test_02_ssrf_protection_blocks_untrusted_and_metadata_destinations() -> None:
    # Trusted internal Docker service URL succeeds
    assert validate_connection_endpoint("APEX_ERP", "http://apex_erp_api:8101") == "http://apex_erp_api:8101"

    # Cross-provider bypass (DMS endpoint on ERP connector) blocked
    with pytest.raises(ApiException) as exc:
        validate_connection_endpoint("APEX_ERP", "http://apex_dms_api:8102")
    assert exc.value.code == "SSRF_BLOCKED"

    # Arbitrary localhost, loopback, private IP, cloud metadata, and internal SCC backend blocked
    for bad_url in (
        "http://localhost:8101",
        "http://127.0.0.1:8000",
        "http://169.254.169.254/latest/meta-data",
        "https://169.254.169.254",
        "https://127.0.0.1:8101",
        "https://10.0.0.5:8101",
        "https://192.168.1.10:8101",
        "http://postgres:5432",
        "http://user:pass@apex_erp_api:8101",
    ):
        with pytest.raises(ApiException) as exc:
            validate_connection_endpoint("APEX_ERP", bad_url)
        assert exc.value.status_code == 422


def test_03_connection_crud_rbac_multi_tenant_isolation_and_zero_secret_leakage(
    client, db_session
) -> None:
    org_a_admin = auth_headers(client, "s.lindholm@apex-manufacturing.com")
    org_a_auditor = auth_headers(client, "m.klein@apex-manufacturing.com")
    org_b_admin = auth_headers(client, "e.vance@apex-aerospace.com")

    # Catalog lists all 4 Apex connectors
    cat_res = client.get("/api/v1/integrations/connections/catalog", headers=org_a_admin)
    assert cat_res.status_code == 200
    codes = [c["sourceSystemCode"] for c in cat_res.json()["data"]]
    assert codes == ["APEX_ERP", "APEX_DMS", "APEX_QMS", "APEX_MAIL"]

    # Non-configure role (Compliance Auditor) blocked from creating connection (403)
    secret_val = "live-secret-apex-erp-key-xyz"
    forbid = client.post(
        "/api/v1/integrations/connections",
        headers=org_a_auditor,
        json={
            "sourceSystemCode": "APEX_ERP",
            "connectionName": "Unauthorized Attempt",
            "apiBaseUrl": "http://apex_erp_api:8101",
            "apiKey": secret_val,
            "externalTenantRef": "org-helios-mfg-001",
        },
    )
    assert forbid.status_code == 403

    # Org A Admin creates connection
    created_res = client.post(
        "/api/v1/integrations/connections",
        headers=org_a_admin,
        json={
            "sourceSystemCode": "APEX_ERP",
            "connectionName": "ApexERP Primary",
            "description": "Primary manufacturing ERP",
            "apiBaseUrl": "http://apex_erp_api:8101",
            "apiKey": secret_val,
            "externalTenantRef": "org-helios-mfg-001",
        },
    )
    assert created_res.status_code == 201, created_res.text
    conn_data = created_res.json()["data"]
    conn_id = conn_data["connectionId"]
    assert conn_data["configurationStatus"] == "CONFIGURED"
    assert conn_data["hasCredential"] is True
    assert secret_val not in created_res.text

    # Legacy /sources endpoint also strips encrypted credential metadata
    sources_res = client.get("/api/v1/integrations/sources", headers=org_a_admin)
    assert sources_res.status_code == 200
    assert secret_val not in sources_res.text
    assert "_encryptedCredential" not in sources_res.text

    # Multi-tenant isolation: Org B cannot see, get, update, test, or deactivate Org A's connection
    org_b_list = client.get("/api/v1/integrations/connections", headers=org_b_admin).json()["data"]
    assert all(c["connectionId"] != conn_id for c in org_b_list)
    assert client.get(f"/api/v1/integrations/connections/{conn_id}", headers=org_b_admin).status_code == 404
    assert client.patch(
        f"/api/v1/integrations/connections/{conn_id}",
        headers=org_b_admin,
        json={"connectionName": "Hijacked"},
    ).status_code in (403, 404)
    assert client.post(f"/api/v1/integrations/connections/{conn_id}/deactivate", headers=org_b_admin).status_code in (403, 404)

    # Rotate credential & update name
    new_secret = "rotated-secret-apex-erp-key-777"
    upd = client.patch(
        f"/api/v1/integrations/connections/{conn_id}",
        headers=org_a_admin,
        json={"connectionName": "ApexERP Primary Rotated", "apiKey": new_secret},
    )
    assert upd.status_code == 200
    assert new_secret not in upd.text and secret_val not in upd.text

    # Audit logs recorded without leaking any secret
    set_rls_org_context(db_session, ORG_A_ID)
    audits = db_session.execute(
        select(AuditLog).where(
            AuditLog.organization_id == ORG_A_ID,
            AuditLog.entity_type == "SourceConnection",
        )
    ).scalars().all()
    actions = {a.action for a in audits}
    assert {"CONNECTION_CREATED", "CONNECTION_CREDENTIAL_ROTATED"}.issubset(actions)
    for a in audits:
        blob = f"{a.details} {json.dumps(a.after_state or {})}"
        assert secret_val not in blob and new_secret not in blob

    # Deactivate connection -> DISABLED
    deact = client.post(f"/api/v1/integrations/connections/{conn_id}/deactivate", headers=org_a_admin)
    assert deact.status_code == 200
    assert deact.json()["data"]["configurationStatus"] == "DISABLED"


def test_04_real_test_connection_against_apex_erp_outcomes_and_zero_ingestion(
    client, db_session, tmp_path: Path
) -> None:
    """Tests real backend-to-backend HTTP probing against an actual ApexERP FastAPI instance
    (using ASGI transport to avoid requiring Docker networking in pytest), verifying SUCCESS,
    AUTHENTICATION_FAILED, TENANT_UNAUTHORIZED, and ZERO business-data ingestion into SCC.
    """
    dataset_root = REPO_ROOT / "data" / "manufacturing_demo"
    erp_cfg = SourceSettings(
        source_system_code="APEX_ERP",
        service_name="ApexERP Live Test",
        database_url=f"sqlite:///{(tmp_path / 'apex_erp_live.db').as_posix()}",
        api_key="real-apex-erp-key-1234",
        allowed_tenants=frozenset({"org-helios-mfg-001"}),
        dataset_root=dataset_root,
        files_root=dataset_root / "apex_erp",
    )
    apex_erp_app = create_apex_erp_app(erp_cfg)
    seed_apex_erp(apex_erp_app.state.db_handle, dataset_root)

    def _asgi_client_factory() -> httpx.Client:
        transport = httpx.WSGITransport(app=None)  # unused; see custom sync bridge below
        return httpx.Client(transport=transport)

    # Use FastAPI TestClient's ASGI-backed sync transport via httpx.Client(transport=...)
    from fastapi.testclient import TestClient

    erp_tc = TestClient(apex_erp_app)

    class _ErpTransport(httpx.BaseTransport):
        def handle_request(self, request: httpx.Request) -> httpx.Response:
            path = request.url.raw_path.decode("ascii")
            r = erp_tc.request(
                method=request.method,
                url=path,
                headers=dict(request.headers),
            )
            return httpx.Response(status_code=r.status_code, headers=dict(r.headers), content=r.content)

    _real_httpx_client = httpx.Client

    def _make_client() -> httpx.Client:
        return _real_httpx_client(transport=_ErpTransport(), follow_redirects=False)

    org_a_admin = auth_headers(client, "s.lindholm@apex-manufacturing.com")

    # Count SCC business rows before testing
    set_rls_org_context(db_session, ORG_A_ID)
    events_before = db_session.query(IngestionEvent).filter(IngestionEvent.organization_id == ORG_A_ID).count()
    pos_before = db_session.query(PurchaseOrder).filter(PurchaseOrder.organization_id == ORG_A_ID).count()

    # 1. Create connection with VALID key & tenant -> Test -> CONNECTED (SUCCESS)
    c_res = client.post(
        "/api/v1/integrations/connections",
        headers=org_a_admin,
        json={
            "sourceSystemCode": "APEX_ERP",
            "connectionName": "ApexERP Live Verified",
            "apiBaseUrl": "http://apex_erp_api:8101",
            "apiKey": "real-apex-erp-key-1234",
            "externalTenantRef": "org-helios-mfg-001",
        },
    )
    assert c_res.status_code == 201
    conn_id = c_res.json()["data"]["connectionId"]

    with patch("app.modules.integrations.connection_service.httpx.Client", side_effect=lambda **kw: _make_client()):
        t_ok = client.post(f"/api/v1/integrations/connections/{conn_id}/test", headers=org_a_admin)
        assert t_ok.status_code == 200, t_ok.text
        body_ok = t_ok.json()["data"]
        assert body_ok["outcome"] == "SUCCESS"
        assert body_ok["apiVersion"] == "1.0.0"
        assert body_ok["capabilitiesVerified"] is True
        assert body_ok["connection"]["configurationStatus"] == "CONNECTED"
        assert body_ok["connection"]["lastSuccessfulTestAt"] is not None

        # 2. Draft test with WRONG API key -> AUTHENTICATION_FAILED
        t_bad_auth = client.post(
            "/api/v1/integrations/connections/test-draft",
            headers=org_a_admin,
            json={
                "sourceSystemCode": "APEX_ERP",
                "apiBaseUrl": "http://apex_erp_api:8101",
                "apiKey": "wrong-key-0000",
                "externalTenantRef": "org-helios-mfg-001",
            },
        )
        assert t_bad_auth.status_code == 200
        assert t_bad_auth.json()["data"]["outcome"] == "AUTHENTICATION_FAILED"

        # 3. Draft test with UNAUTHORIZED tenant -> TENANT_UNAUTHORIZED
        t_bad_tenant = client.post(
            "/api/v1/integrations/connections/test-draft",
            headers=org_a_admin,
            json={
                "sourceSystemCode": "APEX_ERP",
                "apiBaseUrl": "http://apex_erp_api:8101",
                "apiKey": "real-apex-erp-key-1234",
                "externalTenantRef": "org-unauthorized-999",
            },
        )
        assert t_bad_tenant.status_code == 200
        assert t_bad_tenant.json()["data"]["outcome"] == "TENANT_UNAUTHORIZED"

    # Confirm ZERO business records or ingestion events were created in SCC
    set_rls_org_context(db_session, ORG_A_ID)
    assert db_session.query(IngestionEvent).filter(IngestionEvent.organization_id == ORG_A_ID).count() == events_before
    assert db_session.query(PurchaseOrder).filter(PurchaseOrder.organization_id == ORG_A_ID).count() == pos_before
