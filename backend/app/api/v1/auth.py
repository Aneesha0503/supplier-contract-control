from fastapi import APIRouter, Depends, Request
from pydantic import EmailStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import write_audit_log
from app.core.database import get_db, set_rls_bypass, set_rls_org_context
from app.core.schemas import ApiException, ApiModel, make_response
from app.core.security import (
    ROLE_LABELS,
    ROLE_PERMISSIONS,
    CurrentUser,
    check_login_rate_limit,
    create_access_token,
    get_current_user,
    record_login_attempt,
    verify_password,
)
from app.models.entities import LegalEntity, Organization, Plant, RevokedToken, User

router = APIRouter(tags=["Auth & Organization"])


class LoginRequest(ApiModel):
    email: EmailStr
    password: str


@router.post("/auth/login")
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    email_norm = payload.email.lower().strip()
    client_ip = request.client.host if request.client else "unknown"

    # 1. Check brute-force rate limit BEFORE verifying credentials
    try:
        check_login_rate_limit(db, email=email_norm, client_ip=client_ip)
    except ApiException:
        # Audit rate-limit block if account exists
        set_rls_bypass(db, True)
        try:
            existing_user = db.execute(select(User).where(User.email == email_norm)).scalar_one_or_none()
            if existing_user is not None:
                write_audit_log(
                    db,
                    organization_id=existing_user.organization_id,
                    actor=None,
                    module="Settings",
                    action="USER_LOGIN_RATE_LIMITED",
                    entity_type="User",
                    entity_ref=email_norm,
                    outcome="Rejected",
                    details=f"Login rate limit triggered for {email_norm} from IP {client_ip}.",
                )
                db.commit()
        finally:
            set_rls_bypass(db, False)
        raise

    # 2. Controlled pre-auth lookup by email (user's org_id is not yet known)
    set_rls_bypass(db, True)
    try:
        user = db.execute(select(User).where(User.email == email_norm)).scalar_one_or_none()
    finally:
        set_rls_bypass(db, False)

    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        record_login_attempt(db, email=email_norm, client_ip=client_ip, succeeded=False)
        if user is not None:
            set_rls_org_context(db, user.organization_id)
            write_audit_log(
                db,
                organization_id=user.organization_id,
                actor=None,
                module="Settings",
                action="USER_LOGIN_FAILED",
                entity_type="User",
                entity_ref=email_norm,
                outcome="Rejected",
                details=f"Failed authentication attempt for {email_norm} from IP {client_ip}.",
            )
        db.commit()
        raise ApiException(
            status_code=401,
            code="INVALID_CREDENTIALS",
            message="Invalid email or password.",
        )

    set_rls_org_context(db, user.organization_id)
    record_login_attempt(db, email=email_norm, client_ip=client_ip, succeeded=True)

    token, expires_in, jti, token_exp = create_access_token(
        user_id=user.id,
        organization_id=user.organization_id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
    )

    actor = CurrentUser(
        id=user.id,
        organization_id=user.organization_id,
        home_organization_id=user.organization_id,
        email=user.email,
        full_name=user.full_name,
        title=user.title,
        role=user.role,
        jti=jti,
        token_exp=token_exp,
    )
    write_audit_log(
        db,
        organization_id=user.organization_id,
        actor=actor,
        module="Settings",
        action="USER_LOGIN",
        entity_type="User",
        entity_ref=user.email,
        outcome="Success",
        details=f"JWT session (jti={str(jti)[:8]}) issued for {user.email} ({actor.role_label}) from {client_ip}.",
    )
    db.commit()

    return make_response(
        {
            "accessToken": token,
            "tokenType": "bearer",
            "expiresIn": expires_in,
            "user": {
                "id": str(actor.id),
                "name": actor.full_name,
                "initials": actor.initials,
                "title": actor.title,
                "email": actor.email,
                "role": actor.role,
                "roleLabel": ROLE_LABELS.get(actor.role, actor.role),
                "organizationId": str(actor.organization_id),
                "permissions": sorted(ROLE_PERMISSIONS.get(actor.role, set())),
            },
        }
    )


@router.post("/auth/logout")
def logout(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Invalidate the active JWT immediately by recording its jti in revoked_tokens."""
    set_rls_org_context(db, current_user.home_organization_id)
    existing = db.execute(
        select(RevokedToken).where(
            RevokedToken.jti == current_user.jti,
            RevokedToken.organization_id == current_user.home_organization_id,
        )
    ).scalar_one_or_none()
    if existing is None:
        db.add(
            RevokedToken(
                jti=current_user.jti,
                organization_id=current_user.home_organization_id,
                user_id=current_user.id,
                expires_at=current_user.token_exp,
                reason="user_logout",
            )
        )
    write_audit_log(
        db,
        organization_id=current_user.home_organization_id,
        actor=current_user,
        module="Settings",
        action="USER_LOGOUT",
        entity_type="User",
        entity_ref=current_user.email,
        outcome="Success",
        details=f"JWT session (jti={str(current_user.jti)[:8]}) revoked on logout.",
    )
    db.commit()
    return make_response({"revoked": True, "jti": str(current_user.jti)})


@router.get("/auth/me")
def get_me(current_user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    org = db.execute(
        select(Organization).where(Organization.id == current_user.organization_id)
    ).scalar_one()

    return make_response(
        {
            "id": str(current_user.id),
            "name": current_user.full_name,
            "initials": current_user.initials,
            "title": current_user.title,
            "email": current_user.email,
            "role": current_user.role,
            "roleLabel": current_user.role_label,
            "organizationId": str(current_user.organization_id),
            "homeOrganizationId": str(current_user.home_organization_id),
            "isCrossTenantAdmin": current_user.is_cross_tenant_admin,
            "organizationCode": org.code,
            "organizationName": org.name,
            "permissions": sorted(ROLE_PERMISSIONS.get(current_user.role, set())),
        }
    )


@router.get("/admin/organizations")
def get_my_organization_hierarchy(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Strict multi-tenant isolation: only returns the active authorized organization hierarchy."""
    org = db.execute(
        select(Organization).where(Organization.id == current_user.organization_id)
    ).scalar_one()
    entities = db.execute(
        select(LegalEntity)
        .where(LegalEntity.organization_id == current_user.organization_id)
        .order_by(LegalEntity.code)
    ).scalars().all()
    plants = db.execute(
        select(Plant)
        .where(Plant.organization_id == current_user.organization_id)
        .order_by(Plant.code)
    ).scalars().all()

    plants_by_entity: dict[str, list[dict]] = {}
    for plant in plants:
        plants_by_entity.setdefault(str(plant.legal_entity_id), []).append(
            {
                "id": str(plant.id),
                "code": plant.code,
                "name": plant.name,
                "timezone": plant.timezone,
            }
        )

    return make_response(
        [
            {
                "id": str(org.id),
                "code": org.code,
                "name": org.name,
                "defaultCurrency": org.default_currency,
                "defaultTimezone": org.default_timezone,
                "retentionYears": org.retention_years,
                "legalEntities": [
                    {
                        "id": str(le.id),
                        "code": le.code,
                        "name": le.name,
                        "country": le.country,
                        "taxRegistration": le.tax_registration,
                        "functionalCurrency": le.functional_currency,
                        "plants": plants_by_entity.get(str(le.id), []),
                    }
                    for le in entities
                ],
            }
        ]
    )
