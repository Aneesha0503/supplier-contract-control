"""WP-27B Security Verification: Granular RBAC, Maker-Checker SoD, and Transactional Audit Logging
across all 5 SCC V4 routers (/api/v1/v4/*).
"""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db, set_rls_org_context
from app.core.security import CurrentUser, get_current_user
from app.main import create_app
from app.models.entities import AuditLog, Organization, User
from app.models.v4_supplier_mdm import V4SupplierGroupORM, V4SupplierLegalEntityORM


def test_all_v4_write_routes_enforce_require_permission() -> None:
    """SEC-02 invariant: every POST/PUT/PATCH/DELETE route across all 5 V4 routers must use require_permission()."""
    from app.api.v1 import (
        v4_contracts,
        v4_domains,
        v4_foundation,
        v4_global_automotive,
        v4_operations,
        v4_suppliers,
    )

    v4_routers = (
        v4_foundation.router,
        v4_suppliers.router,
        v4_contracts.router,
        v4_operations.router,
        v4_global_automotive.router,
        v4_domains.router,
    )
    unprotected: list[str] = []
    v4_write_count = 0
    for rtr in v4_routers:
        for route in rtr.routes:
            if not isinstance(route, APIRoute):
                continue
            write_methods = route.methods & {"POST", "PUT", "PATCH", "DELETE"}
            if not write_methods:
                continue
            v4_write_count += 1
            dep_names = [
                getattr(d.call, "__name__", "")
                for d in route.dependant.dependencies
            ]
            # require_permission returns inner `_checker` closure; bare get_current_user is disallowed on writes
            if "_checker" not in dep_names:
                unprotected.append(f"{sorted(write_methods)} {route.path} (deps={dep_names})")

    assert v4_write_count >= 25, f"Expected >=25 V4 write endpoints, found {v4_write_count}"
    assert unprotected == [], f"V4 write endpoints missing require_permission(): {unprotected}"


def _make_user(org_id: UUID, role: str, name: str, email: str) -> CurrentUser:
    return CurrentUser(
        id=uuid4(),
        organization_id=org_id,
        home_organization_id=org_id,
        email=email,
        full_name=name,
        title=role,
        role=role,
        jti=f"jti_{uuid4().hex[:8]}",
        token_exp=9999999999,
    )


def test_v4_rbac_sod_and_transactional_audit_logs(db_session: Session) -> None:
    """Verify SEC-02 (RBAC 403), SEC-05 (SoD 403 on merge & sanctions review), and SEC-10 (AuditLog rows)."""
    org = db_session.scalar(select(Organization).limit(1))
    assert org is not None, "Expected seeded organization in test DB"
    org_id = org.id
    set_rls_org_context(db_session, org_id)

    auditor = _make_user(org_id, "COMPLIANCE_AUDITOR", "Alice Auditor", "alice.auditor@scc.test")
    vp = _make_user(org_id, "VP_PROCUREMENT", "Victor VP", "victor.vp@scc.test")
    admin = _make_user(org_id, "ORG_ADMIN", "Owen Admin", "owen.admin@scc.test")

    # Insert backing User rows so AuditLog.actor_id FK (if present) is satisfied
    for u in (auditor, vp, admin):
        db_session.add(
            User(
                id=u.id,
                organization_id=org_id,
                email=u.email,
                full_name=u.full_name,
                title=u.title,
                role=u.role,
                password_hash="test_hash",
                is_active=True,
            )
        )
    db_session.flush()

    active_user: list[CurrentUser] = [auditor]

    app = create_app()
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_current_user] = lambda: active_user[0]

    client = TestClient(app)

    # 1. SEC-02: COMPLIANCE_AUDITOR lacks org:manage and supplier:create -> 403 FORBIDDEN_RBAC
    r_forbid_bu = client.post(
        "/api/v1/v4/foundation/business-units",
        json={"corporate_org_id": str(uuid4()), "unit_code": "BU-TEST", "name": "Test BU"},
    )
    assert r_forbid_bu.status_code == 403
    assert r_forbid_bu.json()["error"]["code"] == "FORBIDDEN_RBAC"

    r_forbid_sup = client.post(
        "/api/v1/v4/suppliers/groups",
        json={"group_code": "SG-FORBID", "name": "Forbidden Group", "headquarters_country_code": "US"},
    )
    assert r_forbid_sup.status_code == 403
    assert r_forbid_sup.json()["error"]["code"] == "FORBIDDEN_RBAC"

    # 2. SEC-10: Authorized ORG_ADMIN creates tolerance profile -> 201 + immutable AuditLog row
    active_user[0] = admin
    r_tol = client.post(
        "/api/v1/v4/foundation/tolerance-profiles",
        json={
            "profile_code": f"TOL-{uuid4().hex[:6].upper()}",
            "name": "WP27B Test Tolerance",
            "domain_scope": "GOODS",
            "price_variance_pct": "1.5000",
            "qty_variance_pct": "2.0000",
            "amount_threshold": "500.0000",
            "currency_code": "USD",
        },
    )
    assert r_tol.status_code == 201, r_tol.text
    tol_code = r_tol.json()["data"]["profileCode"]
    audit_tol = db_session.scalar(
        select(AuditLog).where(
            AuditLog.organization_id == org_id,
            AuditLog.action == "V4_TOLERANCE_PROFILE_CREATED",
            AuditLog.entity_ref == tol_code,
        )
    )
    assert audit_tol is not None and audit_tol.actor_id == admin.id

    # 3. SEC-05 (SoD): Merge candidate proposer (VP) CANNOT review their own merge -> 403 SOD_VIOLATION
    active_user[0] = vp
    r_merge = client.post(
        "/api/v1/v4/suppliers/merge-candidates",
        json={
            "entity_domain": "SUPPLIER_LEGAL_ENTITY",
            "source_entity_id": str(uuid4()),
            "target_entity_id": str(uuid4()),
            "match_score": "0.92",
            "match_reasons": ["TAX_ID_MATCH"],
        },
    )
    assert r_merge.status_code == 201, r_merge.text
    cand_id = r_merge.json()["data"]["id"]

    r_self_review = client.post(
        f"/api/v1/v4/suppliers/merge-candidates/{cand_id}/review",
        json={"decision": "APPROVED_MERGE", "decision_reason": "Self-approval must fail"},
    )
    assert r_self_review.status_code == 403
    assert r_self_review.json()["error"]["code"] == "SOD_VIOLATION"

    # Distinct authorized reviewer (COMPLIANCE_AUDITOR has supplier:verify_mapping) succeeds + writes AuditLog
    active_user[0] = auditor
    r_other_review = client.post(
        f"/api/v1/v4/suppliers/merge-candidates/{cand_id}/review",
        json={"decision": "APPROVED_MERGE", "decision_reason": "Independent auditor verification"},
    )
    assert r_other_review.status_code == 200, r_other_review.text
    audit_merge = db_session.scalar(
        select(AuditLog).where(
            AuditLog.organization_id == org_id,
            AuditLog.action == "V4_MERGE_CANDIDATE_REVIEWED",
            AuditLog.entity_ref == cand_id,
        )
    )
    assert audit_merge is not None and audit_merge.actor_id == auditor.id

    # 4. SEC-05 (SoD): Sanctions screening recorder (VP) CANNOT review/override their own screening
    sg = V4SupplierGroupORM(
        id=uuid4(), organization_id=org_id, group_code=f"SG-{uuid4().hex[:6]}", name="Sanctions Test Group", headquarters_country_code="US"
    )
    db_session.add(sg)
    db_session.flush()
    sle = V4SupplierLegalEntityORM(
        id=uuid4(), organization_id=org_id, supplier_group_id=sg.id, entity_code=f"SLE-{uuid4().hex[:6]}", legal_name="Sanctions Test Entity", country_code="US"
    )
    db_session.add(sle)
    db_session.flush()

    active_user[0] = vp
    r_scr = client.post(
        "/api/v1/v4/global-automotive/sanctions/screenings",
        json={
            "screening_code": f"SCR-{uuid4().hex[:6]}",
            "supplier_legal_entity_id": str(sle.id),
            "list_provider": "OFAC",
            "list_version": "2026.12",
            "match_score": "0.88",
            "matched_name": "Sanctions Test Entity",
        },
    )
    assert r_scr.status_code == 201, r_scr.text
    scr_id = r_scr.json()["data"]["id"]

    r_self_scr = client.post(
        f"/api/v1/v4/global-automotive/sanctions/screenings/{scr_id}/review",
        json={"review_status": "FALSE_POSITIVE", "review_notes": "Self override must fail"},
    )
    assert r_self_scr.status_code == 403
    assert r_self_scr.json()["error"]["code"] == "SOD_VIOLATION"

    active_user[0] = auditor
    r_other_scr = client.post(
        f"/api/v1/v4/global-automotive/sanctions/screenings/{scr_id}/review",
        json={"review_status": "FALSE_POSITIVE", "review_notes": "Verified independent clearance"},
    )
    assert r_other_scr.status_code == 200, r_other_scr.text
    audit_scr = db_session.scalar(
        select(AuditLog).where(
            AuditLog.organization_id == org_id,
            AuditLog.action == "V4_SANCTIONS_SCREENING_REVIEWED",
            AuditLog.entity_ref == scr_id,
        )
    )
    assert audit_scr is not None and audit_scr.actor_id == auditor.id
