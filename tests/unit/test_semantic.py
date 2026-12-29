"""FR-004 relation scope and authorization before PostgreSQL preparation."""

from unittest.mock import Mock

import pytest
from psycopg import pq

from querypilot.database.environments import DatabaseEnvironment
from querypilot.database.semantic import (
    QueryAuthorizationError,
    RelationVisitor,
    validate_semantics,
)
from querypilot.queries.validation import validate_safety, validate_syntax

ENV = DatabaseEnvironment("auction", "127.0.0.1", 5434, "querypilot_test", "auction")


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("WITH items AS (SELECT * FROM items) SELECT * FROM items", ["items"]),
        ("WITH items AS (SELECT 1) SELECT * FROM auction.items", ["items"]),
        (
            "WITH a AS (SELECT * FROM items), b AS (SELECT * FROM a) SELECT * FROM b",
            ["items"],
        ),
        ("WITH a AS (SELECT * FROM b), b AS (SELECT 1) SELECT * FROM a", ["b"]),
        (
            "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL "
            "SELECT i+1 FROM n WHERE i<2) SELECT * FROM n",
            [],
        ),
        (
            "SELECT * FROM (WITH t AS (SELECT 1) SELECT * FROM t) x JOIN t ON true",
            ["t"],
        ),
    ],
)
def test_visible_ctes(query: str, expected: list[str]) -> None:
    visitor = RelationVisitor()
    visitor(validate_syntax(query))
    assert [relation.relname for relation in visitor.relations] == expected


@pytest.mark.parametrize("relation", ["public.items", "querypilot_test.auction.items"])
def test_explicit_scope_rejected_before_lookup(relation: str) -> None:
    db = Mock()
    query = f"SELECT * FROM {relation}"
    statements = validate_syntax(query)
    validate_safety(statements)
    with pytest.raises(QueryAuthorizationError):
        validate_semantics(db, query, statements, ENV)
    db.execute.assert_not_called()
    db.pgconn.prepare.assert_not_called()


@pytest.mark.parametrize(
    "metadata",
    [
        ("auction", "r", False, True),
        ("auction", "r", True, False),
        ("auction", "v", True, True),
        ("public", "r", True, True),
    ],
)
def test_rejected_relation_prevents_preparation(
    metadata: tuple[str, str, bool, bool],
) -> None:
    db = Mock()
    db.execute.return_value.fetchone.return_value = metadata
    query = "SELECT * FROM items"
    statements = validate_syntax(query)
    validate_safety(statements)
    with pytest.raises(QueryAuthorizationError):
        validate_semantics(db, query, statements, ENV)
    db.pgconn.prepare.assert_not_called()


def test_only_metadata_is_executed() -> None:
    db = Mock()
    db.info.encoding = "utf-8"
    db.execute.return_value.fetchone.return_value = ("auction", "r", True, True)
    db.pgconn.prepare.return_value.status = pq.ExecStatus.COMMAND_OK
    query = "  SELECT name FROM items WHERE item_id = 1;  "
    statements = validate_syntax(query)
    validate_safety(statements)
    validate_semantics(db, query, statements, ENV)
    db.execute.assert_called_once()
    lookup, params = db.execute.call_args.args
    assert "pg_catalog.pg_class" in lookup
    assert params == ("items", None, None)
    db.pgconn.prepare.assert_called_once_with(b"", query.encode())
