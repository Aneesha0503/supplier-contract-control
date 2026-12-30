import os
import subprocess
import sys
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401 - ensure all 40 ORM models register on Base.metadata
from app.core.database import Base, clear_rls_context, create_db_engine, get_db
from app.core.db_privileges import APP_RUNTIME_ROLE, validate_all_tables_classified
from app.main import create_app
from app.seed import DEV_SEED_PASSWORD, seed_database

BACKEND_DIR = Path(__file__).resolve().parent.parent
TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://scc_app:scc_app_password@localhost:5432/supplier_contract_control_test",
)
TEST_ADMIN_DATABASE_URL = os.environ.get(
    "TEST_ADMIN_DATABASE_URL",
    "postgresql+psycopg://scc_test_migrator:scc_test_migrator_password@localhost:5432/supplier_contract_control_test",
)


def _assert_dedicated_test_database(url: str) -> None:
    """Hard safety guard: refuse destructive test cleanup on any non-test database."""
    db_name = url.rsplit("/", 1)[-1].split("?", 1)[0].lower()
    assert "test" in db_name, (
        f"Refusing to run destructive test fixture cleanup against non-test database '{db_name}'. "
        "Set TEST_DATABASE_URL / TEST_ADMIN_DATABASE_URL to a dedicated '*_test' database."
    )


def _metadata_truncate_sql() -> str:
    """Build TRUNCATE statement strictly scoped to mutable SQLAlchemy Base.metadata tables (preserving static v4_ref_* seeds)."""
    static_ref_tables = {
        "v4_ref_countries",
        "v4_ref_currencies",
        "v4_ref_incoterms",
        "v4_ref_languages",
        "v4_ref_units_of_measure",
    }
    table_names = sorted(t for t in Base.metadata.tables.keys() if t not in static_ref_tables)
    assert len(table_names) >= 22, "Expected SQLAlchemy Base.metadata tables to be registered."
    quoted = ", ".join(f'public."{name}"' for name in table_names)
    return f"TRUNCATE TABLE {quoted} CASCADE"


def sync_test_runtime_privileges(admin_eng) -> None:
    """Apply centralized least-privilege policy from `app.core.db_privileges` on test DBs.

    Consumes the single source of truth (`TABLE_PRIVILEGE_POLICY`) and fails closed
    if any application table is unclassified. Never grants DELETE on governed tables
    or UPDATE/DELETE on immutable/append-only tables.
    """
    _assert_dedicated_test_database(str(admin_eng.url))
    with admin_eng.begin() as conn:
        conn.execute(text(f"GRANT USAGE ON SCHEMA public TO {APP_RUNTIME_ROLE}"))
        conn.execute(text(f"GRANT SELECT ON public.alembic_version TO {APP_RUNTIME_ROLE}"))

        table_rows = conn.execute(
            text(
                "SELECT tablename FROM pg_tables "
                "WHERE schemaname = 'public' AND tablename <> 'alembic_version'"
            )
        ).fetchall()
        specs = validate_all_tables_classified({row[0] for row in table_rows})
        for spec in specs:
            priv_sql = ", ".join(spec.granted_privileges)
            conn.execute(
                text(f'REVOKE ALL ON public."{spec.table_name}" FROM PUBLIC, {APP_RUNTIME_ROLE}')
            )
            conn.execute(
                text(f'GRANT {priv_sql} ON public."{spec.table_name}" TO {APP_RUNTIME_ROLE}')
            )


def run_alembic_as_admin(*args: str, sync_privileges: bool = True) -> subprocess.CompletedProcess[str]:
    """Execute Alembic DDL commands against the isolated test DB using TEST_ADMIN_DATABASE_URL."""
    _assert_dedicated_test_database(TEST_ADMIN_DATABASE_URL)
    env = {**os.environ, "DATABASE_URL": TEST_ADMIN_DATABASE_URL}
    alembic_exe = Path(sys.executable).parent / ("alembic.exe" if os.name == "nt" else "alembic")
    res = subprocess.run(
        [str(alembic_exe), *args],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode == 0 and sync_privileges and args and args[0] == "upgrade":
        adm_eng = create_db_engine(TEST_ADMIN_DATABASE_URL)
        try:
            sync_test_runtime_privileges(adm_eng)
        finally:
            adm_eng.dispose()
    return res


@pytest.fixture(scope="session")
def admin_pg_engine():
    _assert_dedicated_test_database(TEST_ADMIN_DATABASE_URL)
    eng = create_db_engine(TEST_ADMIN_DATABASE_URL)
    yield eng
    eng.dispose()


@pytest.fixture(scope="session")
def pg_engine(admin_pg_engine):
    _assert_dedicated_test_database(TEST_DATABASE_URL)
    _assert_dedicated_test_database(TEST_ADMIN_DATABASE_URL)

    # Reset test schema cleanly using admin/migrator role and apply migrations (0001 -> head)
    with admin_pg_engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))

    res = run_alembic_as_admin("upgrade", "head", sync_privileges=False)
    assert res.returncode == 0, f"Alembic upgrade failed:\nSTDOUT: {res.stdout}\nSTDERR: {res.stderr}"
    sync_test_runtime_privileges(admin_pg_engine)

    # Tests & application sessions run strictly as the unprivileged runtime role (scc_app)
    eng = create_db_engine(TEST_DATABASE_URL)
    yield eng
    eng.dispose()


@pytest.fixture()
def db_session(pg_engine, admin_pg_engine) -> Generator[Session, None, None]:
    _assert_dedicated_test_database(TEST_DATABASE_URL)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=pg_engine)

    # Clean strictly SQLAlchemy metadata tables between tests using admin role on isolated test DB
    with admin_pg_engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.rls_bypass', 'on', true)"))
        conn.execute(text(_metadata_truncate_sql()))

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
