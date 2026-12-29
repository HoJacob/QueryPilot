"""FR-004 reader session checks without a PostgreSQL server."""

from unittest.mock import patch

import psycopg
import pytest
from pydantic import SecretStr

from querypilot.config import Settings
from querypilot.database.connection import DatabaseConnectionError, open_connection
from querypilot.database.environments import DatabaseEnvironment

ENV = DatabaseEnvironment("auction", "127.0.0.1", 5434, "querypilot_test", "auction")
READER = "querypilot_reader"
EXPECTED = (
    ENV.database,
    READER,
    READER,
    "on",
    "10000",
    "2000",
    ["pg_catalog", "auction"],
)


@pytest.fixture
def settings() -> Settings:
    return Settings(_env_file=None, reader_password=SecretStr("unit-test-only"))


@pytest.mark.parametrize("password", [None, "", " \t\n"])
def test_missing_credentials_never_connect(password: str | None) -> None:
    settings = Settings(
        _env_file=None,
        reader_password=(SecretStr(password) if password is not None else None),
    )
    with patch("psycopg.connect") as connect:
        with (
            pytest.raises(DatabaseConnectionError, match="Reader password"),
            open_connection(ENV, settings),
        ):
            pytest.fail("Unexpected connection")
        connect.assert_not_called()


@pytest.mark.parametrize(
    "field",
    range(len(EXPECTED)),
    ids=[
        "database",
        "session_user",
        "current_user",
        "read_only",
        "statement_timeout",
        "lock_timeout",
        "search_path",
    ],
)
def test_mismatch_closes_before_yield(settings: Settings, field: int) -> None:
    row = list(EXPECTED)
    row[field] = "unexpected"
    with patch("psycopg.connect") as connect:
        db = connect.return_value
        db.execute.return_value.fetchone.return_value = tuple(row)
        with (
            pytest.raises(DatabaseConnectionError, match="verification failed"),
            open_connection(ENV, settings),
        ):
            pytest.fail("Unverified connection reached the caller")
        db.close.assert_called_once_with()


def test_verification_error_closes_connection(settings: Settings) -> None:
    with patch("psycopg.connect") as connect:
        db = connect.return_value
        db.execute.side_effect = psycopg.OperationalError("disconnected")
        with (
            pytest.raises(DatabaseConnectionError) as error,
            open_connection(ENV, settings),
        ):
            pytest.fail("Unexpected connection")
        assert isinstance(error.value.__cause__, psycopg.OperationalError)
        db.close.assert_called_once_with()


def test_caller_error_closes_connection(settings: Settings) -> None:
    with patch("psycopg.connect") as connect:
        db = connect.return_value
        db.execute.return_value.fetchone.return_value = EXPECTED
        with pytest.raises(LookupError), open_connection(ENV, settings) as connection:
            db.close.assert_not_called()
            assert connection is db
            raise LookupError("caller failed")
        db.close.assert_called_once_with()
