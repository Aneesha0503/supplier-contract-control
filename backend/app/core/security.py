from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional
from uuid import UUID, uuid4

import bcrypt
import jwt
from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import (
    get_db,
    resolve_tenant_for_authenticated_user,
    resolve_tenant_for_platform_admin,
    set_rls_org_context,
)
from app.core.schemas import ApiException

bearer_scheme = HTTPBearer(auto_error=False)

ROLE_LABELS: dict[str, str] = {
    "VP_PROCUREMENT": "VP Procurement",
    "PROCUREMENT_LEAD": "Procurement Lead",
    "COMPLIANCE_AUDITOR": "Compliance Auditor",
    "FINANCE_CONTROLLER": "Finance Controller",
    "ORG_ADMIN": "Organization Admin",
    "PLATFORM_ADMIN": "Platform Admin",
}

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "VP_PROCUREMENT": {
        "supplier:create",
        "supplier:update",
        "supplier:configure_monitoring",
        "supplier:review_identity_candidates",
        "supplier:verify_mapping",
        "supplier:manage_integration_exceptions",
        "contract:create",
        "contract:amend",
        "contract:review_amendment",
        "contract:verify_version",
        "obligation:verify_activate",
        "investigation:run_on_demand",
        "case:create",
        "case:reassign",
        "case:verify_evidence",
        "case:run_ai_investigation",
        "case:verified_closure",
        "workflow:approve_recovery",
        "workflow:delegate",
        "recovery:record_settlement",
        "rules:edit",
        "integrations:sync",
        "service:manage_sla_waiver",
        "doc_intel:view_extractions",
        "doc_intel:review_facts",
        "doc_intel:submit_correction",
        "doc_intel:approve_correction",
        "doc_intel:approve_obligation",
        "doc_intel:escalate_review",
    },
    "PROCUREMENT_LEAD": {
        "supplier:create",
        "supplier:update",
        "supplier:configure_monitoring",
        "supplier:review_identity_candidates",
        "supplier:manage_integration_exceptions",
        "contract:create",
        "contract:amend",
        "obligation:verify_activate",
        "investigation:run_on_demand",
        "case:create",
        "case:reassign",
        "case:verify_evidence",
        "case:run_ai_investigation",
        "rules:edit",
        "mapping:resolve_quarantine",
        "doc_intel:view_extractions",
        "doc_intel:review_facts",
        "doc_intel:submit_correction",
        "doc_intel:approve_obligation",
        "doc_intel:escalate_review",
    },
    "COMPLIANCE_AUDITOR": {
        "supplier:review_identity_candidates",
        "supplier:verify_mapping",
        "contract:review_amendment",
        "investigation:run_on_demand",
        "case:verify_evidence",
        "case:run_ai_investigation",
        "doc_intel:view_extractions",
        "doc_intel:review_facts",
        "doc_intel:submit_correction",
        "doc_intel:approve_correction",
        "doc_intel:approve_obligation",
        "doc_intel:escalate_review",
    },
    "FINANCE_CONTROLLER": {
        "contract:review_amendment",
        "contract:verify_version",
        "investigation:run_on_demand",
        "case:verify_evidence",
        "case:verified_closure",
        "workflow:approve_recovery",
        "workflow:delegate",
        "recovery:record_settlement",
        "doc_intel:view_extractions",
        "doc_intel:review_facts",
        "doc_intel:approve_correction",
        "doc_intel:escalate_review",
    },
    "ORG_ADMIN": {
        "supplier:create",
        "supplier:update",
        "supplier:configure_monitoring",
        "supplier:review_identity_candidates",
        "supplier:verify_mapping",
        "supplier:manage_integration_exceptions",
        "contract:create",
        "contract:amend",
        "contract:verify_version",
        "integrations:configure",
        "integrations:sync",
        "mapping:edit",
        "mapping:resolve_quarantine",
        "rules:edit",
        "org:manage",
        "workflow:delegate",
        "doc_intel:view_extractions",
    },
    "PLATFORM_ADMIN": {
        "supplier:create",
        "supplier:update",
        "supplier:configure_monitoring",
        "supplier:review_identity_candidates",
        "supplier:verify_mapping",
        "supplier:manage_integration_exceptions",
        "contract:create",
        "contract:amend",
        "contract:review_amendment",
        "contract:verify_version",
        "obligation:verify_activate",
        "investigation:run_on_demand",
        "case:create",
        "case:reassign",
        "case:verify_evidence",
        "case:run_ai_investigation",
        "case:verified_closure",
        "workflow:approve_recovery",
        "workflow:delegate",
        "recovery:record_settlement",
        "rules:edit",
        "integrations:configure",
        "integrations:sync",
        "mapping:edit",
        "mapping:resolve_quarantine",
        "org:manage",
        "platform:manage",
        "service:manage_sla_waiver",
        "doc_intel:view_extractions",
        "doc_intel:review_facts",
        "doc_intel:submit_correction",
        "doc_intel:approve_correction",
        "doc_intel:approve_obligation",
        "doc_intel:escalate_review",
    },
}


@dataclass(frozen=True)
class CurrentUser:
    id: UUID
    organization_id: UUID
    home_organization_id: UUID
    email: str
    full_name: str
    title: str
    role: str
    jti: UUID
    token_exp: datetime
    is_cross_tenant_admin: bool = False
    cross_tenant_reason: Optional[str] = None

    @property
    def role_label(self) -> str:
        return ROLE_LABELS.get(self.role, self.role)

    @property
    def initials(self) -> str:
        parts = [p for p in self.full_name.split() if p]
        if len(parts) >= 2:
            return f"{parts[0][0]}{parts[-1][0]}".upper()
        return (self.full_name[:2] or "US").upper()

    def has_permission(self, action: str) -> bool:
        return action in ROLE_PERMISSIONS.get(self.role, set())


def hash_password(plain_password: str) -> str:
    return bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))


def create_access_token(
    *,
    user_id: UUID,
    organization_id: UUID,
    email: str,
    full_name: str,
    role: str,
    expires_minutes: int | None = None,
) -> tuple[str, int, UUID, datetime]:
    ttl = expires_minutes or settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=ttl)
    jti = uuid4()
    payload = {
        "sub": str(user_id),
        "org_id": str(organization_id),
        "email": email,
        "name": full_name,
        "role": role,
        "jti": str(jti),
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    token = jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    return token, ttl * 60, jti, exp


def decode_access_token(token: str) -> dict:
    try:
        return jwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
        )
    except jwt.ExpiredSignatureError as exc:
        raise ApiException(
            status_code=401,
            code="TOKEN_EXPIRED",
            message="Authentication token has expired. Please sign in again.",
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise ApiException(
            status_code=401,
            code="INVALID_TOKEN",
            message="Invalid authentication token.",
        ) from exc


def check_login_rate_limit(db: Session, *, email: str, client_ip: str) -> None:
    from app.models.entities import LoginAttempt

    window_start = datetime.now(timezone.utc) - timedelta(
        minutes=settings.LOGIN_RATE_LIMIT_WINDOW_MINUTES
    )
    failed_count = db.execute(
        select(func.count(LoginAttempt.id)).where(
            LoginAttempt.email == email.lower(),
            LoginAttempt.client_ip == client_ip,
            LoginAttempt.succeeded.is_(False),
            LoginAttempt.attempted_at >= window_start,
        )
    ).scalar_one()

    if int(failed_count) >= settings.LOGIN_MAX_FAILED_ATTEMPTS:
        raise ApiException(
            status_code=429,
            code="LOGIN_RATE_LIMITED",
            message=(
                f"Too many failed login attempts for '{email}'. "
                f"Try again after {settings.LOGIN_RATE_LIMIT_WINDOW_MINUTES} minutes."
            ),
        )


def record_login_attempt(db: Session, *, email: str, client_ip: str, succeeded: bool) -> None:
    from app.models.entities import LoginAttempt

    db.add(
        LoginAttempt(
            email=email.lower(),
            client_ip=client_ip,
            succeeded=succeeded,
        )
    )


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    target_org_header: Optional[str] = Header(default=None, alias="X-Target-Organization-Id"),
    cross_tenant_reason: Optional[str] = Header(default=None, alias="X-Cross-Tenant-Reason"),
    db: Session = Depends(get_db),
) -> CurrentUser:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise ApiException(
            status_code=401,
            code="AUTHENTICATION_REQUIRED",
            message="Bearer JWT authentication is required.",
        )

    payload = decode_access_token(credentials.credentials)
    try:
        user_id = UUID(payload["sub"])
        home_org_id = UUID(payload["org_id"])
        jti = UUID(payload["jti"])
        token_exp = datetime.fromtimestamp(int(payload["exp"]), tz=timezone.utc)
    except (KeyError, ValueError, TypeError) as exc:
        raise ApiException(
            status_code=401,
            code="MALFORMED_TOKEN_CLAIMS",
            message="JWT token is missing required identity, organization, or jti claims.",
        ) from exc

    from app.core.audit import write_audit_log
    from app.models.entities import Organization, RevokedToken, User

    # Authoritatively verify active tenant membership via Modified Option A SECURITY DEFINER resolver
    # BEFORE binding transaction-local `app.current_tenant_id`.
    verified_tenant = resolve_tenant_for_authenticated_user(db, user_id, home_org_id)
    if verified_tenant is None:
        raise ApiException(
            status_code=401,
            code="USER_NOT_FOUND_OR_INACTIVE",
            message="Authenticated user is inactive or does not belong to an active organization.",
        )

    # Set PostgreSQL RLS context to the verified home tenant BEFORE querying user/revocations
    set_rls_org_context(db, home_org_id)

    revoked = db.execute(
        select(RevokedToken).where(
            RevokedToken.jti == jti,
            RevokedToken.organization_id == home_org_id,
        )
    ).scalar_one_or_none()
    if revoked is not None:
        raise ApiException(
            status_code=401,
            code="TOKEN_REVOKED",
            message="Authentication token has been invalidated. Please sign in again.",
        )

    user = db.execute(
        select(User).where(
            User.id == user_id,
            User.organization_id == home_org_id,
            User.is_active.is_(True),
        )
    ).scalar_one_or_none()

    if user is None:
        raise ApiException(
            status_code=401,
            code="USER_NOT_FOUND_OR_INACTIVE",
            message="Authenticated user is inactive or does not belong to the claimed organization.",
        )

    # Capture primitive user fields BEFORE any commit or RLS tenant switch
    u_id = user.id
    u_email = user.email
    u_full_name = user.full_name
    u_title = user.title
    u_role = user.role

    effective_org_id = home_org_id
    is_cross_tenant = False
    reason_clean: Optional[str] = None

    if target_org_header:
        try:
            requested_org_id = UUID(target_org_header)
        except ValueError as exc:
            raise ApiException(
                status_code=422,
                code="INVALID_TARGET_ORGANIZATION",
                message="X-Target-Organization-Id must be a valid UUID.",
            ) from exc

        if requested_org_id != home_org_id:
            base_actor = CurrentUser(
                id=u_id,
                organization_id=home_org_id,
                home_organization_id=home_org_id,
                email=u_email,
                full_name=u_full_name,
                title=u_title,
                role=u_role,
                jti=jti,
                token_exp=token_exp,
            )
            if u_role != "PLATFORM_ADMIN":
                write_audit_log(
                    db,
                    organization_id=home_org_id,
                    actor=base_actor,
                    module="Settings",
                    action="CROSS_TENANT_ACCESS_DENIED",
                    entity_type="Organization",
                    entity_ref=str(requested_org_id),
                    outcome="Rejected",
                    details=(
                        f"Blocked cross-tenant access attempt by non-Platform-Admin "
                        f"'{u_email}' ({u_role}) to org {requested_org_id}."
                    ),
                )
                db.commit()
                raise ApiException(
                    status_code=403,
                    code="CROSS_TENANT_FORBIDDEN",
                    message=(
                        "Cross-tenant access is strictly prohibited. Only explicitly authorized "
                        "Platform Administrators may assume another organization's scope."
                    ),
                )

            if not cross_tenant_reason or len(cross_tenant_reason.strip()) < 10:
                raise ApiException(
                    status_code=400,
                    code="CROSS_TENANT_REASON_REQUIRED",
                    message=(
                        "Platform Administrator cross-tenant access requires an explicit "
                        "X-Cross-Tenant-Reason header (minimum 10 characters) for audit compliance."
                    ),
                )

            target_tenant = resolve_tenant_for_platform_admin(db, u_id, requested_org_id)
            if target_tenant is None:
                raise ApiException(
                    status_code=404,
                    code="ORGANIZATION_NOT_FOUND",
                    message=f"Target organization '{requested_org_id}' was not found.",
                )

            target_code = target_tenant["tenant_key"]
            reason_clean = cross_tenant_reason.strip()
            effective_org_id = requested_org_id
            is_cross_tenant = True

            # Record explicit dual-organization audit trail using two scoped SET LOCAL
            # `app.current_tenant_id` contexts — zero RLS bypass required!
            audit_details = (
                f"Platform Admin {u_email} accessed org {target_code} ({requested_org_id}) "
                f"on {request.method} {request.url.path}. Reason: {reason_clean}"
            )
            set_rls_org_context(db, home_org_id)
            write_audit_log(
                db,
                organization_id=home_org_id,
                actor=base_actor,
                module="Settings",
                action="PLATFORM_ADMIN_CROSS_TENANT_ACCESS",
                entity_type="Organization",
                entity_ref=target_code,
                outcome="Flagged",
                details=audit_details,
            )
            db.flush()
            set_rls_org_context(db, requested_org_id)
            write_audit_log(
                db,
                organization_id=requested_org_id,
                actor=base_actor,
                module="Settings",
                action="PLATFORM_ADMIN_CROSS_TENANT_ACCESS",
                entity_type="Organization",
                entity_ref=target_code,
                outcome="Flagged",
                details=audit_details,
            )
            db.commit()
            set_rls_org_context(db, effective_org_id)

    return CurrentUser(
        id=u_id,
        organization_id=effective_org_id,
        home_organization_id=home_org_id,
        email=u_email,
        full_name=u_full_name,
        title=u_title,
        role=u_role,
        jti=jti,
        token_exp=token_exp,
        is_cross_tenant_admin=is_cross_tenant,
        cross_tenant_reason=reason_clean,
    )


def require_permission(action: str) -> Callable[[CurrentUser], CurrentUser]:
    def _checker(current_user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if not current_user.has_permission(action):
            raise ApiException(
                status_code=403,
                code="FORBIDDEN_RBAC",
                message=(
                    f"Role '{current_user.role_label}' does not have permission '{action}'. "
                    "Backend RBAC policy blocked this action."
                ),
            )
        return current_user

    return _checker
