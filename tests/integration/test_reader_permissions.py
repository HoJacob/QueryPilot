"""FR-004 PostgreSQL authorization on the dedicated, disposable test instance."""

import os
import secrets
import sys
import time
from collections.abc import Callable, Iterator
from unittest.mock import patch
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from pydantic import SecretStr

from querypilot.config import Settings
from querypilot.database.connection import open_connection
from querypilot.database.environments import build_environment_registry
from querypilot.database.semantic import (
    QueryAuthorizationError,
    QuerySemanticError,
    validate_semantics,
)
from querypilot.main import create_app
from querypilot.queries.validation import validate_safety, validate_syntax
from scripts.provision_reader import (
    Connection,
    check_target,
    credentials,
    main,
    provision,
)
from tests.integration.test_auction_dataset import (
    COUNTS,
    dataset_scripts,
    fingerprints,
    verify_data,
)

pytestmark = pytest.mark.integration


def connect(user: str, password: str) -> Connection:
    return psycopg.connect(
        host="127.0.0.1",
        hostaddr="127.0.0.1",
        port=5434,
        dbname="querypilot_test",
        user=user,
        password=password,
        require_auth="scram-sha-256",
        connect_timeout=5,
        options="-c statement_timeout=60000",
    )


def clean_state(db: Connection) -> None:
    check_target(db, "test")
    # Only restore PostgreSQL 17's original effective PUBLIC grants.
    if db.execute("""
        SELECT to_regrole('querypilot_reader') IS NULL,
               to_regnamespace('auction') IS NULL,
               (SELECT array_agg(privilege_type ORDER BY privilege_type)
                FROM pg_database d, aclexplode(coalesce(datacl,acldefault('d',datdba)))
                WHERE datname=current_database() AND grantee=0),
               (SELECT array_agg(privilege_type) FROM pg_namespace, aclexplode(nspacl)
                WHERE nspname='public' AND grantee=0)
    """).fetchone() != (True, True, ["CONNECT", "TEMPORARY"], ["USAGE"]):
        pytest.fail("Expected a clean test database with stock PUBLIC privileges")


@pytest.fixture(scope="module")
def baseline() -> Iterator[Connection]:
    # Local tests may use a fresh random credential instead of storing a secret.
    with pytest.MonkeyPatch.context() as env:
        if "QUERYPILOT_TEST_READER_PASSWORD" not in os.environ:
            env.setenv("QUERYPILOT_TEST_READER_PASSWORD", secrets.token_urlsafe(32))
        admin, _ = credentials("test")
        with connect("querypilot_test", admin) as db:
            db.autocommit = True
            with db.transaction():
                clean_state(db)
                for script in dataset_scripts():
                    db.execute(script)
                provision(db, "test")
                before = fingerprints(db)
                created = db.execute("""
                    SELECT 'querypilot_reader'::regrole::oid,
                           'auction'::regnamespace::oid
                """).fetchone()
            try:
                yield db
                verify_data(db)
                assert fingerprints(db) == before
            finally:
                with db.transaction():
                    check_target(db, "test")
                    if (
                        db.execute("""
                        SELECT to_regrole('querypilot_reader')::oid,
                               to_regnamespace('auction')::oid
                    """).fetchone()
                        != created
                    ):
                        pytest.fail("Fixture ownership changed, refusing cleanup")
                    db.execute("""
                        DROP TABLE auction.bids, auction.item_categories, auction.items,
                                   auction.categories, auction.users;
                        DROP SCHEMA auction;
                        REVOKE CONNECT ON DATABASE querypilot_test
                            FROM querypilot_reader;
                        DROP ROLE querypilot_reader;
                        GRANT TEMPORARY, CONNECT ON DATABASE querypilot_test TO PUBLIC;
                        GRANT USAGE ON SCHEMA public TO PUBLIC;
                    """)
                    clean_state(db)


@pytest.fixture
def reader(baseline: Connection) -> Iterator[Connection]:
    with connect("querypilot_reader", credentials("test")[1]) as db:
        with db.transaction(force_rollback=True):
            db.execute("SET TRANSACTION READ WRITE")
            assert db.execute("SHOW transaction_read_only").fetchone() == ("off",)
            assert db.execute("""
                SELECT current_user, session_user, current_database()
            """).fetchone() == (
                "querypilot_reader",
                "querypilot_reader",
                "querypilot_test",
            )
            yield db


def test_reader_login(baseline: Connection) -> None:
    with pytest.raises(
        psycopg.OperationalError, match="password authentication failed"
    ):
        connect("querypilot_reader", secrets.token_urlsafe(32))
    with connect("querypilot_reader", credentials("test")[1]) as db:
        assert db.pgconn.used_password
        assert db.execute("SHOW transaction_read_only").fetchone() == ("on",)
        assert db.execute("SHOW search_path").fetchone() == ("pg_catalog, auction",)


def test_dataset_access(reader: Connection) -> None:
    for name, count in COUNTS.items():
        assert reader.execute(
            sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(name))
        ).fetchone() == (count,)
    assert reader.execute("""
        SELECT count(*) FROM pg_indexes WHERE schemaname='auction'
    """).fetchone() == (7,)
    assert reader.execute("""
        SELECT count(DISTINCT tablename) FROM pg_stats WHERE schemaname='auction'
    """).fetchone() == (5,)


def test_reader_privileges(reader: Connection) -> None:
    assert (
        reader.execute("""
        SELECT rolsuper, rolcreatedb, rolcreaterole, rolinherit, rolreplication,
               rolbypassrls, EXISTS(SELECT FROM pg_auth_members WHERE member=r.oid),
               EXISTS(SELECT FROM pg_database WHERE datdba=r.oid),
               EXISTS(SELECT FROM pg_namespace WHERE nspowner=r.oid),
               EXISTS(SELECT FROM pg_class WHERE relowner=r.oid),
               has_database_privilege(current_database(),'CREATE,TEMP'),
               has_schema_privilege('public','CREATE,USAGE'),
               has_schema_privilege('auction','CREATE')
        FROM pg_roles r WHERE rolname=current_user
    """).fetchone()
        == (False,) * 13
    )
    assert reader.execute("""
        SELECT count(*) FROM pg_class
        WHERE relnamespace='auction'::regnamespace AND relkind='r'
        AND has_table_privilege(oid,
            'SELECT WITH GRANT OPTION,INSERT,UPDATE,DELETE,'
            'TRUNCATE,REFERENCES,TRIGGER,MAINTAIN')
    """).fetchone() == (0,)


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO auction.categories VALUES (101,'New')",
        "UPDATE auction.items SET name='test' WHERE item_id=1",
        "DELETE FROM auction.bids WHERE bid_id=1",
        "TRUNCATE auction.bids",
        "DROP TABLE auction.bids",
        "ALTER TABLE auction.items ADD COLUMN extra int",
        "CREATE INDEX unauthorized ON auction.items(seller_id)",
        "CREATE TABLE auction.extra(id int)",
        "CREATE TABLE public.extra(id int)",
        "CREATE TEMP TABLE extra(id int)",
        "CREATE SCHEMA extra",
        "ALTER SCHEMA auction RENAME TO changed",
        "CREATE FUNCTION auction.extra() RETURNS int LANGUAGE SQL AS 'SELECT 1'",
        "SET ROLE querypilot_test",
        "CREATE ROLE unauthorized",
        "ALTER ROLE querypilot_reader SUPERUSER",
        "GRANT pg_read_all_data TO querypilot_reader",
        "SELECT rolpassword FROM pg_authid",
    ],
)
def test_permission_denied(reader: Connection, statement: str) -> None:
    with pytest.raises(psycopg.errors.InsufficientPrivilege) as error:
        reader.execute(statement)
    assert error.value.sqlstate == "42501"


def test_repeat_provisioning(
    baseline: Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys, "argv", ["provision_reader.py", "test"])
    main()
    # A different supplied password must not silently rotate the existing one.
    monkeypatch.setenv("QUERYPILOT_TEST_READER_PASSWORD", secrets.token_urlsafe(32))
    with pytest.raises(
        psycopg.OperationalError, match="password authentication failed"
    ):
        main()


def test_wrong_target_rejected(baseline: Connection) -> None:
    # Only inspect the existing test connection, never open a development session.
    with pytest.raises(ValueError, match="Unexpected administrative connection"):
        check_target(baseline, "dev")


def test_require_test_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("QUERYPILOT_TEST_READER_PASSWORD", raising=False)
    with pytest.raises(ValueError):
        credentials("test")
    monkeypatch.setenv(
        "QUERYPILOT_TEST_READER_PASSWORD", os.environ["QUERYPILOT_TEST_PASSWORD"]
    )
    with pytest.raises(ValueError):
        credentials("test")
    monkeypatch.delenv("QUERYPILOT_TEST_PASSWORD")
    with pytest.raises(ValueError):
        credentials("test")


@pytest.mark.parametrize(
    "change",
    [
        "ALTER ROLE querypilot_reader CREATEDB",
        "GRANT pg_read_all_data TO querypilot_reader",
        "GRANT UPDATE ON auction.items TO querypilot_reader",
        "ALTER TABLE auction.bids OWNER TO querypilot_reader",
        "ALTER TABLE auction.bids RENAME TO other",
        "GRANT TEMPORARY ON DATABASE querypilot_test TO PUBLIC",
        "CREATE SCHEMA unrelated",
        "GRANT USAGE ON SCHEMA public TO PUBLIC",
        "GRANT SELECT ON auction.users TO querypilot_reader WITH GRANT OPTION",
        "ALTER ROLE querypilot_reader SET search_path=public",
    ],
)
def test_reject_drift(baseline: Connection, change: str) -> None:
    db = baseline
    with db.transaction(force_rollback=True):
        db.execute(change)
        with pytest.raises(psycopg.errors.RaiseException):
            provision(db, "test")


@pytest.fixture
def reader_settings(baseline: Connection, monkeypatch: pytest.MonkeyPatch) -> Settings:
    # Prevent libpq service or address overrides from redirecting the test login.
    for name in ("PGSERVICE", "PGHOSTADDR"):
        monkeypatch.delenv(name, raising=False)
    return Settings(
        _env_file=None,
        app_name="Test",
        auction_host="127.0.0.1",
        auction_port=5434,
        auction_database="querypilot_test",
        auction_schema="auction",
        reader_password=SecretStr(credentials("test")[1]),
    )


def test_application_reader_connection(reader_settings: Settings) -> None:
    settings = reader_settings
    environment = build_environment_registry(settings).resolve("auction")
    with open_connection(environment, settings) as db:
        assert (db.info.hostaddr, db.info.port) == ("127.0.0.1", 5434)
        assert db.info.user == "querypilot_reader"
        assert db.execute("SELECT count(*) FROM auction.items").fetchone() == (100000,)
    assert db.closed


@pytest.mark.parametrize(
    ("query", "error"),
    [
        ("SELECT name FROM items", None),
        (
            "SELECT i.name, b.amount FROM auction.items i JOIN bids b USING (item_id)",
            None,
        ),
        ("WITH items AS (SELECT name FROM items) SELECT name FROM items", None),
        ("SELECT 1 / 0", None),  # Execution would fail. Preparation must succeed.
        ("SELECT salary FROM items", QuerySemanticError),
        ("SELECT * FROM missing_table", QuerySemanticError),
        ("SELECT name + 5 FROM items", QuerySemanticError),
        (
            "SELECT item_id FROM items i JOIN bids b ON i.item_id=b.item_id",
            QuerySemanticError,
        ),
        ("SELECT * FROM pg_class", QueryAuthorizationError),
        (
            "WITH x AS (SELECT * FROM pg_catalog.pg_class) SELECT * FROM x",
            QueryAuthorizationError,
        ),
    ],
)
def test_reader_semantics(
    reader_settings: Settings, query: str, error: type[ValueError] | None
) -> None:
    statements = validate_syntax(query)
    validate_safety(statements)
    environment = build_environment_registry(reader_settings).resolve("auction")
    with open_connection(environment, reader_settings) as db:
        if error is None:
            validate_semantics(db, query, statements, environment)
        else:
            with pytest.raises(error):
                validate_semantics(db, query, statements, environment)


# Exercise HTTP requests against the same module-scoped disposable baseline.
@pytest.fixture
def api(reader_settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(reader_settings)) as client:
        yield client


@pytest.mark.parametrize(
    "query",
    [
        "  SELECT *\nFROM items WHERE seller_id = 42;  ",
        "SELECT i.name, max(b.amount) AS highest FROM auction.items i "
        "LEFT JOIN bids b ON i.item_id=b.item_id GROUP BY i.item_id, i.name",
        "SELECT username FROM users WHERE user_id IN (SELECT seller_id FROM items)",
        "WITH ids AS (SELECT user_id FROM users) SELECT count(*) FROM ids",
        "SELECT pg_catalog.lower(username) FROM users",
        "SELECT TRIM(LEADING FROM username) FROM users WHERE user_id > 1",
        "WITH items AS (SELECT item_id FROM items) SELECT * FROM items",
        "SELECT 1 / 0",  # Must prepare only. Execution would raise division by zero.
    ],
)
def test_api_success(api: TestClient, query: str) -> None:
    ids = set()
    for _ in range(2):
        response = api.post(
            "/queries", json={"environment_id": "auction", "query": query}
        )
        assert response.status_code == 200
        data = response.json()
        assert data["query"] == query
        assert data["environment_id"] == "auction"
        assert data["status"] == "received"
        assert UUID(data["request_id"]).version == 4
        ids.add(data["request_id"])
    assert len(ids) == 2


@pytest.mark.parametrize(
    ("payload", "reason"),
    [
        ({"query": "SELECT 1"}, "missing"),
        ({"query": "SELECT 1", "environment_id": ""}, "value_error"),
        ({"query": "SELECT 1", "environment_id": "  "}, "value_error"),
        ({"query": "SELECT 1", "environment_id": "other"}, "UNKNOWN_ENVIRONMENT"),
        ({"query": "SELECT * FROM", "environment_id": "auction"}, "INVALID_SQL_SYNTAX"),
        ({"query": "DELETE FROM items", "environment_id": "auction"}, "UNSAFE_SQL"),
        ({"query": "SELECT 1; SELECT 2", "environment_id": "auction"}, "UNSAFE_SQL"),
    ],
)
def test_api_rejected_before_connect(
    api: TestClient, payload: dict[str, str], reason: str
) -> None:
    with patch(
        "psycopg.connect", side_effect=AssertionError("Unexpected database login")
    ) as connect_spy:
        response = api.post("/queries", json=payload)
        connect_spy.assert_not_called()
    assert response.status_code == 422
    detail = response.json()["detail"]
    if reason in ("missing", "value_error"):
        assert detail[0]["type"] == reason
        assert detail[0]["loc"] == ["body", "environment_id"]
        assert detail[0]["msg"]
    else:
        assert detail["code"] == reason
        assert detail["message"]


@pytest.mark.parametrize(
    ("query", "status"),
    [
        ("SELECT * FROM items", 200),
        ("SELECT * FROM missing_table", 422),
        ("SELECT missing_column FROM items", 422),
        ("SELECT username, count(*) FROM users", 422),
        ("SELECT 'invalid'::integer", 422),
        ("SELECT 1 UNION SELECT 1,2", 422),
        ("SELECT * FROM public.items", 403),
        ("SELECT * FROM pg_class", 403),
        ("WITH pg_class AS (SELECT * FROM pg_class) SELECT * FROM pg_class", 403),
        ("SELECT * FROM (SELECT * FROM pg_catalog.pg_class) AS hidden", 403),
    ],
)
def test_api_session_lifecycle(
    api: TestClient, query: str, status: int, baseline: Connection
) -> None:
    # Observe the actual driver login and session. Keep the real validation workflow.
    real_connect: Callable[..., Connection] = psycopg.connect
    sessions: list[tuple[Connection, int]] = []

    def observe(**kwargs: object) -> Connection:
        assert kwargs["hostaddr"] == "127.0.0.1"
        assert kwargs["port"] == 5434
        assert kwargs["dbname"] == "querypilot_test"
        assert kwargs["user"] == "querypilot_reader"
        db: Connection = real_connect(**kwargs)
        sessions.append((db, db.info.backend_pid))
        return db

    with patch("psycopg.connect", side_effect=observe):
        response = api.post(
            "/queries", json={"query": query, "environment_id": "auction"}
        )
    assert response.status_code == status
    if status != 200:
        detail = response.json()["detail"]
        assert detail["code"] == (
            "INVALID_SQL_SEMANTICS" if status == 422 else "UNAUTHORIZED_DATABASE_ACCESS"
        )
        assert detail["message"]
        assert query not in response.text
    [(db, pid)] = sessions
    assert db.closed
    # Server-side disconnect processing can lag behind libpq closing the socket.
    deadline = time.monotonic() + 2
    while baseline.execute(
        "SELECT 1 FROM pg_stat_activity WHERE pid=%s", (pid,)
    ).fetchone():
        if time.monotonic() >= deadline:
            pytest.fail("Reader session remained open after request")
        time.sleep(0.01)


@pytest.mark.parametrize(
    "failure", ["missing", "incorrect", "unavailable", "denied", "path"]
)
def test_api_database_failures(
    baseline: Connection,
    reader_settings: Settings,
    failure: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    supplied = secrets.token_urlsafe(32)
    if failure == "missing":
        reader_settings.reader_password = None
    if failure == "incorrect":
        reader_settings.reader_password = SecretStr(supplied)
    changes = {
        "unavailable": (
            "ALTER ROLE querypilot_reader CONNECTION LIMIT 0",
            "ALTER ROLE querypilot_reader CONNECTION LIMIT -1",
        ),
        "denied": (
            "REVOKE SELECT ON auction.items FROM querypilot_reader",
            "GRANT SELECT ON auction.items TO querypilot_reader",
        ),
        "path": (
            "ALTER ROLE querypilot_reader SET search_path=auction,pg_catalog",
            "ALTER ROLE querypilot_reader SET search_path=pg_catalog,auction",
        ),
    }
    if failure in changes:
        baseline.execute(changes[failure][0])
    try:
        with TestClient(create_app(reader_settings)) as client:
            response = client.post(
                "/queries",
                json={"environment_id": "auction", "query": "SELECT * FROM items"},
            )
        assert response.status_code == (403 if failure == "denied" else 503)
        detail = response.json()["detail"]
        assert detail["code"] == (
            "UNAUTHORIZED_DATABASE_ACCESS"
            if failure == "denied"
            else "DATABASE_UNAVAILABLE"
        )
        assert detail["message"]
        output = response.text + caplog.text
        if any(
            value in output
            for value in (
                *credentials("test"),
                supplied,
                "127.0.0.1",
                "5434",
                "querypilot_reader",
                "querypilot_test",
            )
        ):
            pytest.fail("Database detail leaked through API or application logging")
    finally:
        if failure in changes:
            baseline.execute(changes[failure][1])
