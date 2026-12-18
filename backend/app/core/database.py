from collections.abc import Generator
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings


def create_db_engine(url: str):
    connect_args: dict[str, Any] = {}
    kwargs: dict[str, Any] = {"pool_pre_ping": True}

    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
        kwargs.pop("pool_pre_ping", None)

    eng = create_engine(url, connect_args=connect_args, **kwargs)

    if url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _enable_sqlite_fks(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return eng


engine = create_db_engine(settings.DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, class_=Session)


class Base(DeclarativeBase):
    pass


def _is_postgresql(db: Session) -> bool:
    bind = db.get_bind()
    return bind is not None and bind.dialect.name == "postgresql"


def set_rls_org_context(db: Session, organization_id: Optional[UUID]) -> None:
    """Bind PostgreSQL Row-Level Security tenant context for the active session."""
    if not _is_postgresql(db):
        return
    org_str = str(organization_id) if organization_id else ""
    db.execute(text("SELECT set_config('app.rls_bypass', 'off', false)"))
    db.execute(text("SELECT set_config('app.current_org_id', :org_id, false)"), {"org_id": org_str})


def set_rls_bypass(db: Session, enabled: bool) -> None:
    """Controlled internal bypass ONLY for system seed bootstrap & pre-auth login lookup."""
    if not _is_postgresql(db):
        return
    db.execute(
        text("SELECT set_config('app.rls_bypass', :val, false)"),
        {"val": "on" if enabled else "off"},
    )


def clear_rls_context(db: Session) -> None:
    if not _is_postgresql(db):
        return
    try:
        db.execute(text("SELECT set_config('app.current_org_id', '', false)"))
        db.execute(text("SELECT set_config('app.rls_bypass', 'off', false)"))
    except Exception:
        pass


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        clear_rls_context(db)
        yield db
    finally:
        clear_rls_context(db)
        db.close()
