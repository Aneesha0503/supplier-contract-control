from fastapi import APIRouter, Depends, Request
from pydantic import EmailStr
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import write_audit_log
from app.core.database import (
    get_db,
    resolve_login_principal,
    resolve_tenant_for_authenticated_user,
    resolve_tenant_for_platform_admin,
    set_rls_org_context,
)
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
        # Audit rate-limit block via narrowly scoped SECURITY DEFINER resolver (zero RLS bypass)
        existing_principal = resolve_login_principal(db, email_norm)
        if existing_principal is not None:
            set_rls_org_context(db, existing_principal["tenant_id"])
            write_audit_log(
                db,
                organization_id=existing_principal["tenant_id"],
                actor=None,
                module="Settings",
                action="USER_LOGIN_RATE_LIMITED",
                entity_type="User",
                entity_ref=email_norm,
                outcome="Rejected",
                details=f"Login rate limit triggered for {email_norm} from IP {client_ip}.",
            )
            db.commit()
        raise

    # 2. Controlled pre-auth lookup via Modified Option A SECURITY DEFINER resolver
    principal = resolve_login_principal(db, email_norm)

    if (
        principal is None
        or not principal["is_active"]
        or not verify_password(payload.password, principal["password_hash"])
    ):
        record_login_attempt(db, email=email_norm, client_ip=client_ip, succeeded=False)
        if principal is not None:
            set_rls_org_context(db, principal["tenant_id"])
            write_audit_log(
                db,
                organization_id=principal["tenant_id"],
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

    set_rls_org_context(db, principal["tenant_id"])
    record_login_attempt(db, email=email_norm, client_ip=client_ip, succeeded=True)

    token, expires_in, jti, token_exp = create_access_token(
        user_id=principal["user_id"],
        organization_id=principal["tenant_id"],
        email=principal["email"],
        full_name=principal["full_name"],
        role=principal["role"],
    )

    actor = CurrentUser(
        id=principal["user_id"],
        organization_id=principal["tenant_id"],
        home_organization_id=principal["tenant_id"],
        email=principal["email"],
        full_name=principal["full_name"],
        title=principal["title"],
        role=principal["role"],
        jti=jti,
        token_exp=token_exp,
    )
    write_audit_log(
        db,
        organization_id=principal["tenant_id"],
        actor=actor,
        module="Settings",
        action="USER_LOGIN",
        entity_type="User",
        entity_ref=principal["email"],
        outcome="Success",
        details=f"JWT session (jti={str(jti)[:8]}) issued for {principal['email']} ({actor.role_label}) from {client_ip}.",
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
    if current_user.is_cross_tenant_admin:
        tenant = resolve_tenant_for_platform_admin(db, current_user.id, current_user.organization_id)
    else:
        tenant = resolve_tenant_for_authenticated_user(db, current_user.id, current_user.organization_id)
    if tenant is None:
        raise ApiException(
            status_code=401,
            code="TENANT_RESOLUTION_FAILED",
            message="Authenticated tenant context could not be verified.",
        )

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
            "organizationCode": tenant["tenant_key"],
            "organizationName": tenant["tenant_name"],
            "permissions": sorted(ROLE_PERMISSIONS.get(current_user.role, set())),
        }
    )


@router.get("/admin/organizations")
def get_my_organization_hierarchy(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Strict multi-tenant isolation: only returns the active authorized organization hierarchy."""
    if current_user.is_cross_tenant_admin:
        tenant = resolve_tenant_for_platform_admin(db, current_user.id, current_user.organization_id)
    else:
        tenant = resolve_tenant_for_authenticated_user(db, current_user.id, current_user.organization_id)
    if tenant is None:
        raise ApiException(
            status_code=401,
            code="TENANT_RESOLUTION_FAILED",
            message="Authenticated tenant context could not be verified.",
        )
    org = db.execute(
        select(Organization).where(Organization.id == current_user.organization_id)
    ).scalar_one_or_none()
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
                "id": str(tenant["tenant_id"]),
                "code": tenant["tenant_key"],
                "name": tenant["tenant_name"],
                "defaultCurrency": (org.default_currency if org is not None else str(tenant["default_currency"]).strip()),
                "defaultTimezone": (org.default_timezone if org is not None else "UTC"),
                "retentionYears": (org.retention_years if org is not None else 7),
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
