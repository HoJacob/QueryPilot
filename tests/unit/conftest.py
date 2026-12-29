import os
from collections.abc import Iterator
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from psycopg import pq
from pydantic import SecretStr

from querypilot.config import Settings
from querypilot.main import create_app


@pytest.fixture(autouse=True)
def isolate_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    # Pydantic settings match environment variable names case-insensitively.
    for name in list(os.environ):
        if name.upper().startswith("QUERYPILOT_"):
            monkeypatch.delenv(name)


@pytest.fixture
def db_connect(monkeypatch: pytest.MonkeyPatch) -> Mock:
    # Stub the driver boundary. Still run session, authorization and AST checks.
    db = Mock()
    db.info.encoding = "utf-8"
    db.pgconn.prepare.return_value.status = pq.ExecStatus.COMMAND_OK

    def execute(statement: str, params: object = None) -> Mock:
        row: tuple[object, ...]
        if "current_database()" in statement:
            row = (
                "querypilot_test",
                "querypilot_reader",
                "querypilot_reader",
                "on",
                "10000",
                "2000",
                ["pg_catalog", "auction"],
            )
        elif "pg_catalog.pg_class" in statement:
            row = ("auction", "r", True, True)
        else:
            pytest.fail("Unexpected SQL execution")
        return Mock(fetchone=Mock(return_value=row))

    db.execute.side_effect = execute
    connect = Mock(return_value=db)
    monkeypatch.setattr("psycopg.connect", connect)
    return connect


@pytest.fixture
def client(db_connect: Mock) -> Iterator[TestClient]:
    # ok so this creates a default application for each of our tests
    settings = Settings(
        app_name="QueryPilot",
        _env_file=None,
        auction_port=5434,
        auction_database="querypilot_test",
        reader_password=SecretStr("unit-only"),
    )
    app = create_app(settings)

    with TestClient(app) as test_client:
        yield test_client
