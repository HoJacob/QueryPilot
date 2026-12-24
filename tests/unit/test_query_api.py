from uuid import UUID

import pytest
from fastapi.testclient import TestClient


def test_submit_valid_query(client: TestClient) -> None:
    # Arrange
    submit = {"query": "SELECT * FROM users;"}

    # Act
    response = client.post("/queries", json=submit)

    # Assert
    assert response.status_code == 200

    data = response.json()

    assert data["query"] == submit["query"]
    assert data["status"] == "received"
    assert UUID(data["request_id"]).version == 4


# Verify an empty string returns HTTP 422 with a descriptive error message.
def test_reject_empty_query(client: TestClient) -> None:
    # Arrange
    submit = {"query": ""}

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
    submit = {"query": "  \t\n "}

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
    submit: dict[str, str] = {}

    # Act
    response = client.post("/queries", json=submit)

    # Assert
    assert response.status_code == 422
    error = response.json()["detail"][0]
    assert error["loc"] == ["body", "query"]
    assert error["type"] == "missing"


def test_reject_non_string_query(client: TestClient) -> None:
    # Arrange
    submit = {"query": 123}

    # Act
    response = client.post("/queries", json=submit)

    # Assert
    assert response.status_code == 422
    error = response.json()["detail"][0]
    assert error["loc"] == ["body", "query"]
    assert error["type"] == "string_type"


def test_preserve_original_query(client: TestClient) -> None:
    # Arrange
    submit = {"query": "  SELECT *\n\tFROM users;  "}

    # Act
    response = client.post("/queries", json=submit)

    # Assert
    assert response.status_code == 200
    assert response.json()["query"] == submit["query"]


def test_unique_request_ids(client: TestClient) -> None:
    # Arrange
    submit = {"query": "SELECT * FROM users;"}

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
        ("SELECT * FROM", "end"),
        ("-- comment only", "statement"),
        (";;;", "statement"),
    ],
)
def test_reject_invalid_sql_syntax(
    client: TestClient, query: str, message_fragment: str
) -> None:
    response = client.post("/queries", json={"query": query})

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "INVALID_SQL_SYNTAX"
    assert message_fragment in detail["message"].lower()
