"""Test entire query submission API, simulate client sending HTTP request to backend"""

from unittest.mock import Mock
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient


def test_submit_valid_query(client: TestClient) -> None:
    # Arrange
    submit = {"environment_id": "auction", "query": "SELECT * FROM users;"}

    # Act
    response = client.post("/queries", json=submit)

    # Assert
    assert response.status_code == 200

    data = response.json()

    assert data["query"] == submit["query"]
    assert data["environment_id"] == "auction"
    assert data["status"] == "received"
    assert UUID(data["request_id"]).version == 4


# Verify an empty string returns HTTP 422 with a descriptive error message.
def test_reject_empty_query(client: TestClient) -> None:
    # Arrange
    submit = {"environment_id": "auction", "query": ""}

    # Act
    response = client.post("/queries", json=submit)

    # Assert
    assert response.status_code == 422

    data = response.json()
    error = data["detail"][0]
    assert error["type"] == "value_error"
    assert "Query must not be empty" in error["msg"]
    assert error["loc"] == ["body", "query"]


# Verify a query containing only spaces, tabs, or newlines returns HTTP 422.
def test_reject_whitespace_query(client: TestClient) -> None:
    # Arrange
    submit = {"environment_id": "auction", "query": "  \t\n "}

    # Act
    response = client.post("/queries", json=submit)

    # Assert
    assert response.status_code == 422

    data = response.json()
    error = data["detail"][0]
    assert error["type"] == "value_error"
    assert "Query must not be empty" in error["msg"]
    assert error["loc"] == ["body", "query"]


def test_reject_missing_query(client: TestClient) -> None:
    # Arrange
    submit = {"environment_id": "auction"}

    # Act
    response = client.post("/queries", json=submit)

    # Assert
    assert response.status_code == 422
    error = response.json()["detail"][0]
    assert error["loc"] == ["body", "query"]
    assert error["type"] == "missing"


def test_reject_non_string_query(client: TestClient) -> None:
    # Arrange
    submit = {"environment_id": "auction", "query": 123}

    # Act
    response = client.post("/queries", json=submit)

    # Assert
    assert response.status_code == 422
    error = response.json()["detail"][0]
    assert error["loc"] == ["body", "query"]
    assert error["type"] == "string_type"


def test_preserve_original_query(client: TestClient) -> None:
    # Arrange
    submit = {"environment_id": "auction", "query": "  SELECT *\n\tFROM users;  "}

    # Act
    response = client.post("/queries", json=submit)

    # Assert
    assert response.status_code == 200
    assert response.json()["query"] == submit["query"]


def test_unique_request_ids(client: TestClient) -> None:
    # Arrange
    submit = {"environment_id": "auction", "query": "SELECT * FROM users;"}

    # Act
    first = client.post("/queries", json=submit)
    second = client.post("/queries", json=submit)

    # Assert
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["request_id"] != second.json()["request_id"]


@pytest.mark.parametrize(
    ("query", "message_fragment"),
    [
        ("SELEC 1", "selec"),
        ("SELECT 1\x00; DELETE FROM users", "nul"),
        ("SELECT * FROM", "end"),
        ("-- comment only", "statement"),
        (";;;", "statement"),
    ],
)
def test_reject_invalid_sql_syntax(
    client: TestClient, query: str, message_fragment: str, db_connect: Mock
) -> None:
    response = client.post(
        "/queries", json={"environment_id": "auction", "query": query}
    )

    assert response.status_code == 422
    db_connect.assert_not_called()
    detail = response.json()["detail"]
    assert detail["code"] == "INVALID_SQL_SYNTAX"
    assert message_fragment in detail["message"].lower()


# Test supported queries
@pytest.mark.parametrize(
    "query",
    [
        "  WITH ids AS (SELECT user_id FROM users)\nSELECT count(*) FROM ids;  ",
        "SELECT pg_catalog.lower(username) FROM users",
        "SELECT TRIM(LEADING FROM username) FROM users WHERE user_id > 1",
    ],
)
def test_supported_query_submission(client: TestClient, query: str) -> None:
    response = client.post(
        "/queries", json={"environment_id": "auction", "query": query}
    )

    assert response.status_code == 200
    data = response.json()
    assert data["query"] == query
    assert data["environment_id"] == "auction"
    assert data["status"] == "received"
    assert UUID(data["request_id"]).version == 4


# Test prohibited queries
@pytest.mark.parametrize(
    ("query", "reason"),
    [
        ("SELECT 1; SELECT 2", "one sql statement"),
        ("DROP TABLE users", "only select"),
        ("VALUES (1)", "values"),
        ("SELECT * FROM users TABLESAMPLE SYSTEM (1)", "tablesample"),
        ("SELECT 1 OPERATOR(public.=) 1", "operator"),
        ("WITH d AS (DELETE FROM users RETURNING id) SELECT * FROM d", "delete"),
        ("SELECT 1 INTO snapshot", "select into"),
        ("SELECT * FROM users FOR SHARE", "row-locking"),
        ("SELECT lower(unknown_function())", "unknown_function"),
        ("SELECT public.lower('abc')", "outside pg_catalog"),
    ],
)
def test_reject_unsafe_query(
    client: TestClient, query: str, reason: str, db_connect: Mock
) -> None:
    response = client.post(
        "/queries", json={"environment_id": "auction", "query": query}
    )

    assert response.status_code == 422
    db_connect.assert_not_called()
    detail = response.json()["detail"]
    assert detail["code"] == "UNSAFE_SQL"
    assert reason in detail["message"].lower()


@pytest.mark.parametrize(
    "fields",
    [{}, {"environment_id": ""}, {"environment_id": " \t"}, {"environment_id": 123}],
)
def test_invalid_environment(
    client: TestClient, db_connect: Mock, fields: dict[str, object]
) -> None:
    response = client.post("/queries", json={"query": "SELECT 1", **fields})
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "environment_id"]
    db_connect.assert_not_called()


@pytest.mark.parametrize("field", ["host", "password", "connection_string"])
def test_extra_fields_are_private(
    client: TestClient, db_connect: Mock, field: str
) -> None:
    for payload in ({"query": "SELECT 1", "environment_id": "auction"}, {}):
        response = client.post("/queries", json={**payload, field: "sensitive-marker"})
        assert response.status_code == 422
        assert "sensitive-marker" not in response.text
        assert any(e["type"] == "extra_forbidden" for e in response.json()["detail"])
    db_connect.assert_not_called()


def test_unknown_environment(client: TestClient, db_connect: Mock) -> None:
    response = client.post(
        "/queries",
        json={"environment_id": "postgresql://untrusted", "query": "SELECT 1"},
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "UNKNOWN_ENVIRONMENT"
    assert "untrusted" not in response.text
    db_connect.assert_not_called()


@pytest.mark.parametrize("stage", ["connect", "verify", "catalog", "prepare"])
def test_database_unavailable(
    client: TestClient, db_connect: Mock, stage: str, caplog: pytest.LogCaptureFixture
) -> None:
    error = psycopg.OperationalError("sensitive-marker")
    db = db_connect.return_value
    if stage == "connect":
        db_connect.side_effect = error
    elif stage == "verify":
        db.execute.side_effect = error
    elif stage == "catalog":
        db.execute.side_effect = [db.execute.side_effect("current_database()"), error]
    else:
        db.pgconn.prepare.side_effect = error
    response = client.post(
        "/queries", json={"environment_id": "auction", "query": "SELECT * FROM items"}
    )
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "DATABASE_UNAVAILABLE"
    assert "sensitive-marker" not in response.text + caplog.text
    if stage != "connect":
        db.close.assert_called_once_with()
