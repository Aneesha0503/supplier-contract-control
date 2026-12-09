import os
import subprocess
import sys
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from app.core.database import clear_rls_context, create_db_engine, get_db, set_rls_bypass
from app.main import create_app
from app.seed import DEV_SEED_PASSWORD, seed_database

BACKEND_DIR = Path(__file__).resolve().parent.parent
TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://scc_app:scc_app_password@localhost:5432/supplier_contract_control_test",
)


@pytest.fixture(scope="session")
def pg_engine():
    env = {**os.environ, "DATABASE_URL": TEST_DATABASE_URL}
    alembic_exe = Path(sys.executable).parent / ("alembic.exe" if os.name == "nt" else "alembic")

    # Reset schema cleanly and apply authoritative Alembic 0001 migration on real PostgreSQL
    eng = create_db_engine(TEST_DATABASE_URL)
    with eng.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))

    res = subprocess.run(
        [str(alembic_exe), "upgrade", "head"],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"Alembic upgrade failed:\nSTDOUT: {res.stdout}\nSTDERR: {res.stderr}"
    yield eng
    eng.dispose()


@pytest.fixture()
def db_session(pg_engine) -> Generator[Session, None, None]:
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=pg_engine)

    # Clean tables between tests (audit_logs is append-only via trigger, so TRUNCATE CASCADE resets test DB cleanly)
    with pg_engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.rls_bypass', 'on', true)"))
        conn.execute(
            text(
                "TRUNCATE TABLE idempotency_keys, audit_logs, approval_workflows, recovery_claims, "
                "evidence_items, assurance_cases, assurance_checks, assurance_runs, transactions, "
                "documents, obligations, contract_versions, contracts, external_entity_mappings, "
                "suppliers, organization_settings, login_attempts, revoked_tokens, users, plants, "
                "legal_entities, organizations CASCADE"
            )
        )

    session = TestingSessionLocal()
    seed_database(session)
    clear_rls_context(session)
    try:
        yield session
    finally:
        clear_rls_context(session)
        session.close()


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    app = create_app()

    def _override_get_db():
        try:
            clear_rls_context(db_session)
            yield db_session
        finally:
            clear_rls_context(db_session)

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client


def auth_headers(client: TestClient, email: str, password: str = DEV_SEED_PASSWORD) -> dict[str, str]:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, f"Login failed for {email}: {res.text}"
    token = res.json()["data"]["accessToken"]
    return {"Authorization": f"Bearer {token}"}
