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
    "SELECT set_config('app.rls_bypass', 'off', true), "
    "set_config('app.current_org_id', :org_id, true)"
)
_CLEAR_RLS_SQL = text(
    "SELECT set_config('app.current_org_id', '', true), "
    "set_config('app.rls_bypass', 'off', true)"
)
_SET_RLS_BYPASS_SQL = text("SELECT set_config('app.rls_bypass', :val, true)")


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
                    cursor.execute("RESET app.current_org_id")
                    cursor.execute("RESET app.rls_bypass")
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


def set_rls_bypass(db: Session, enabled: bool) -> None:
    """Controlled internal bypass ONLY for system seed bootstrap & pre-auth login lookup.

    Strictly transaction-local (``is_local=true``) and NEVER persisted across commits via
    ``after_begin``. Callers performing multiple commits under bypass must re-enable it
    explicitly inside each transaction.
    """
    if not _is_postgresql(db):
        return
    db.execute(_SET_RLS_BYPASS_SQL, {"val": "on" if enabled else "off"})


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
