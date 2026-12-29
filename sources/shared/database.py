"""Isolated SQLAlchemy 2 database handle per source system."""
from __future__ import annotations

from collections.abc import Generator
from typing import Any

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class SourceDatabase:
    """Encapsulates an independent engine and session factory for one source system."""

    def __init__(self, database_url: str, base_cls: type[DeclarativeBase]) -> None:
        self.database_url = database_url
        self.base_cls = base_cls
        kwargs: dict[str, Any] = {"pool_pre_ping": True}
        connect_args: dict[str, Any] = {}
        if database_url.startswith("sqlite"):
            connect_args["check_same_thread"] = False
            kwargs.pop("pool_pre_ping", None)
        self.engine = create_engine(database_url, connect_args=connect_args, **kwargs)
        self.session_factory = sessionmaker(
            autocommit=False,
            autoflush=False,
            bind=self.engine,
            class_=Session,
        )

    def create_tables(self) -> None:
        self.base_cls.metadata.create_all(bind=self.engine)

    def get_session(self) -> Generator[Session, None, None]:
        db = self.session_factory()
        try:
            yield db
        finally:
            db.close()

    def check_health(self) -> tuple[bool, str]:
        try:
            with self.engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return True, self.engine.dialect.name
        except Exception as exc:
            return False, str(exc)
