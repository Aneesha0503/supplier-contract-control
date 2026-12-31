from collections.abc import Generator
from contextlib import contextmanager
import logging
import sys
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import DeclarativeBase, Session, SessionTransaction, sessionmaker

from app.core.config import settings

logger = logging.getLogger("scc.core.database")

_RLS_ORG_KEY = "_scc_rls_org_id"

_SET_RLS_ORG_SQL = text(
    "SELECT set_config('app.current_tenant_id', :org_id, true)"
)
_CLEAR_RLS_SQL = text(
    "SELECT set_config('app.current_tenant_id', '', true)"
)


def _apply_rls_org_on_connection(connection: Connection, org_str: str) -> None:
    if connection.dialect.name != "postgresql":
        return
    connection.execute(_SET_RLS_ORG_SQL, {"org_id": org_str})


def create_db_engine(url: str, **extra_kwargs: Any):
    """Create a SQLAlchemy engine with PostgreSQL pool-reset RLS defense in depth."""
    connect_args: dict[str, Any] = dict(extra_kwargs.pop("connect_args", {}))
    kwargs: dict[str, Any] = {"pool_pre_ping": True}

    is_sqlite = url.startswith("sqlite")
    is_postgres = url.startswith("postgresql")

    if is_sqlite:
        connect_args["check_same_thread"] = False
        kwargs.pop("pool_pre_ping", None)
    elif is_postgres:
        kwargs.setdefault("pool_reset_on_return", "rollback")

    kwargs.update(extra_kwargs)
    eng = create_engine(url, connect_args=connect_args, **kwargs)

    if is_sqlite:
        @event.listens_for(eng, "connect")
        def _enable_sqlite_fks(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()
    elif is_postgres:
        @event.listens_for(eng, "reset")
        def _reset_pg_rls_gucs(dbapi_connection, connection_record, reset_state):
            """Defense-in-depth reset of custom RLS GUCs when returning a connection to the pool.

            Transaction-local ``set_config(..., true)`` is the primary isolation mechanism.
            This handler additionally clears any stray session-level ``app.current_org_id`` or
            ``app.rls_bypass`` (without invoking ``DISCARD ALL``, preserving prepared statements
            and session parameters) and invalidates the connection if cleanup fails.
            """
            if getattr(reset_state, "terminate_only", False):
                return
            if dbapi_connection is None or getattr(dbapi_connection, "closed", False):
                return
            try:
                in_autocommit = bool(getattr(dbapi_connection, "autocommit", False))
                if not in_autocommit:
                    # Clear any aborted/open transaction before executing RESET.
                    dbapi_connection.rollback()
                cursor = dbapi_connection.cursor()
                try:
                    cursor.execute("RESET app.current_tenant_id")
                finally:
                    cursor.close()
                if not in_autocommit:
                    # Commit so RESET of any session-level GUC persists and the connection
                    # returns to the pool strictly IDLE (not idle-in-transaction).
                    dbapi_connection.commit()
            except Exception as exc:
                logger.warning(
                    "rls.pool_reset_failed: invalidating pooled PostgreSQL connection (%s)",
                    exc,
                )
                if connection_record is not None:
                    connection_record.invalidate(exc)

    return eng


engine = create_db_engine(settings.DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, class_=Session)


@event.listens_for(Session, "after_begin")
def _reapply_session_rls_on_begin(
    session: Session,
    transaction: SessionTransaction,
    connection: Connection,
) -> None:
    """Re-bind the session's tenant context using transaction-local ``set_config(..., true)``.

    Notes:
    - Runs on the ``Connection`` already opened for this transaction (cannot recursively begin
      a new ``Session`` transaction).
    - Skips nested savepoints (``transaction.nested``) because PostgreSQL savepoints inherit
      the enclosing transaction's local GUC values.
    - Never re-applies ``app.rls_bypass``; bypass is strictly single-transaction.
    """
    if transaction.nested:
        return
    org_str = session.info.get(_RLS_ORG_KEY)
    if org_str is None:
        return
    _apply_rls_org_on_connection(connection, org_str)


class Base(DeclarativeBase):
    pass


def _is_postgresql(db: Session) -> bool:
    bind = db.get_bind()
    return bind is not None and bind.dialect.name == "postgresql"


def set_rls_org_context(db: Session, organization_id: Optional[UUID]) -> None:
    """Bind PostgreSQL Row-Level Security tenant context using transaction-local settings.

    PostgreSQL clears the GUC automatically on ``COMMIT`` or ``ROLLBACK`` so pooled connections
    cannot retain a previous tenant's context. The tenant UUID is also recorded in
    ``db.info`` so subsequent transactions opened on this same ``Session`` (e.g. post-commit
    ORM attribute reloads within a single HTTP request) re-bind via ``after_begin`` until
    :func:`clear_rls_context` is called.
    """
    if not _is_postgresql(db):
        return
    org_str = str(organization_id) if organization_id else ""
    was_in_tx = db.in_transaction()
    db.info[_RLS_ORG_KEY] = org_str
    conn = db.connection()
    if was_in_tx:
        _apply_rls_org_on_connection(conn, org_str)


set_tenant_context = set_rls_org_context


def resolve_login_principal(db: Session, email_norm: str) -> Optional[dict[str, Any]]:
    """Resolve an active login principal via Modified Option A SECURITY DEFINER function.

    On PostgreSQL, calls ``platform.resolve_login_principal(p_email)`` owned by the dedicated
    minimally privileged non-superuser role ``scc_tenant_resolver_owner``. Never uses RLS bypass.
    """
    if not email_norm or not email_norm.strip():
        return None
    if _is_postgresql(db):
        row = db.execute(
            text("SELECT * FROM platform.resolve_login_principal(:email)"),
            {"email": email_norm.strip().lower()},
        ).mappings().first()
        return dict(row) if row is not None else None

    # SQLite fallback for isolated unit tests without PostgreSQL schemas
    from sqlalchemy import select
    from app.models.entities import Organization, User

    user = db.execute(select(User).where(User.email == email_norm.strip().lower())).scalar_one_or_none()
    if user is None:
        return None
    org = db.execute(select(Organization).where(Organization.id == user.organization_id)).scalar_one_or_none()
    if org is None:
        return None
    return {
        "user_id": user.id,
        "tenant_id": org.id,
        "tenant_key": org.code,
        "tenant_name": org.name,
        "tenant_status": "active",
        "email": user.email,
        "full_name": user.full_name,
        "title": user.title,
        "role": user.role,
        "password_hash": user.password_hash,
        "is_active": user.is_active,
    }


def resolve_tenant_for_authenticated_user(
    db: Session, user_id: UUID, claimed_tenant_id: UUID
) -> Optional[dict[str, Any]]:
    """Authoritatively verify active user membership in a claimed active tenant."""
    if _is_postgresql(db):
        row = db.execute(
            text(
                "SELECT * FROM platform.resolve_tenant_for_authenticated_user(:user_id, :tenant_id)"
            ),
            {"user_id": user_id, "tenant_id": claimed_tenant_id},
        ).mappings().first()
        return dict(row) if row is not None else None

    from sqlalchemy import select
    from app.models.entities import Organization, User

    user = db.execute(
        select(User).where(
            User.id == user_id,
            User.organization_id == claimed_tenant_id,
            User.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if user is None:
        return None
    org = db.execute(select(Organization).where(Organization.id == claimed_tenant_id)).scalar_one_or_none()
    if org is None:
        return None
    return {
        "tenant_id": org.id,
        "tenant_key": org.code,
        "tenant_name": org.name,
        "tenant_status": "active",
        "default_currency": org.default_currency,
        "user_role": user.role,
    }


def resolve_tenant_for_platform_admin(
    db: Session, actor_user_id: UUID, target_tenant_id: UUID
) -> Optional[dict[str, Any]]:
    """DB-verified PLATFORM_ADMIN target tenant resolution (no arbitrary cross-tenant lookup)."""
    if _is_postgresql(db):
        row = db.execute(
            text(
                "SELECT * FROM platform.resolve_tenant_for_platform_admin(:actor_id, :target_id)"
            ),
            {"actor_id": actor_user_id, "target_id": target_tenant_id},
        ).mappings().first()
        return dict(row) if row is not None else None

    from sqlalchemy import select
    from app.models.entities import Organization, User

    actor = db.execute(
        select(User).where(
            User.id == actor_user_id,
            User.role == "PLATFORM_ADMIN",
            User.is_active.is_(True),
        )
    ).scalar_one_or_none()
    if actor is None:
        return None
    org = db.execute(select(Organization).where(Organization.id == target_tenant_id)).scalar_one_or_none()
    if org is None:
        return None
    return {
        "tenant_id": org.id,
        "tenant_key": org.code,
        "tenant_name": org.name,
        "tenant_status": "active",
        "default_currency": org.default_currency,
    }


def _rollback_or_invalidate(db: Session, *, reason: str, prev_org: Optional[str]) -> None:
    try:
        db.rollback()
    except Exception as rb_exc:
        logger.error(
            "rls.rollback_failed: invalidating session connection to prevent unsafe pool return "
            "(reason=%s, org=%s, err=%s)",
            reason,
            prev_org or "<none>",
            rb_exc,
        )
        try:
            db.invalidate()
        except Exception as inv_exc:
            logger.error("rls.invalidate_failed (err=%s)", inv_exc)
        if sys.exc_info()[1] is None:
            raise


def clear_rls_context(db: Session) -> None:
    """Remove session-bound tenant context and safely clear transaction-local RLS GUCs.

    Rollback policy:
    - Never calls ``db.rollback()`` on a healthy active transaction (preserves caller's
      uncommitted application work).
    - Calls ``db.rollback()`` only when the session's transaction is already inactive/failed
      (``not db.is_active``) or when PostgreSQL rejects ``set_config`` (e.g.
      ``InFailedSqlTransaction``).
    - If rollback itself fails (broken connection), invalidates the session/connection so
      it is never returned to the pool, logs the failure, and preserves any active
      unwinding application exception.
    """
    prev_org = db.info.pop(_RLS_ORG_KEY, None)
    if not _is_postgresql(db):
        return
    if not db.in_transaction():
        return

    if not db.is_active:
        _rollback_or_invalidate(db, reason="inactive_transaction", prev_org=prev_org)
        return

    try:
        db.execute(_CLEAR_RLS_SQL)
    except Exception as exc:
        logger.warning(
            "rls.clear_context_failed: attempting rollback (org=%s, err=%s)",
            prev_org or "<none>",
            exc,
        )
        _rollback_or_invalidate(db, reason="set_config_error", prev_org=prev_org)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency providing a request-scoped session with safe RLS cleanup."""
    db = SessionLocal()
    try:
        clear_rls_context(db)
        yield db
    except BaseException:
        if db.in_transaction():
            db.rollback()
        raise
    finally:
        clear_rls_context(db)
        db.close()


@contextmanager
def rls_org_session(
    organization_id: Optional[UUID],
    *,
    session_factory: sessionmaker = SessionLocal,
) -> Generator[Session, None, None]:
    """Context manager for background workers and scripts needing an isolated tenant session.

    Applies transaction-local RLS context for ``organization_id``, rolls back on unhandled
    exceptions, clears RLS state on exit, and closes the session cleanly.
    """
    db = session_factory()
    try:
        clear_rls_context(db)
        set_rls_org_context(db, organization_id)
        yield db
    except BaseException:
        if db.in_transaction():
            db.rollback()
        raise
    finally:
        clear_rls_context(db)
        db.close()
