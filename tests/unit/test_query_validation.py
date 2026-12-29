"""FR-002 checks PostgreSQL syntax independently of FR-003 safety rules."""

from unittest.mock import patch

import pytest
from pglast import ast

from querypilot.queries.validation import QuerySyntaxError, validate_syntax


@pytest.mark.parametrize("query", ["SELECT 1", "SELECT id FROM users WHERE active;"])
def test_select_returns_single_statement(query: str) -> None:
    statements = validate_syntax(query)

    assert isinstance(statements, tuple)
    (statement,) = statements
    assert isinstance(statement, ast.RawStmt)
    assert isinstance(statement.stmt, ast.SelectStmt)
    assert statement.stmt.targetList


def test_complex_select_preserves_cte_and_join() -> None:
    (statement,) = validate_syntax("""
        WITH totals AS (
            SELECT user_id, sum(amount) AS total
            FROM orders
            GROUP BY user_id
        )
        SELECT u.name, t.total
        FROM users AS u JOIN totals AS t ON u.id = t.user_id
        ORDER BY t.total DESC
    """)

    select = statement.stmt
    assert isinstance(select, ast.SelectStmt)
    assert isinstance(select.withClause, ast.WithClause)
    assert select.withClause.ctes[0].ctename == "totals"
    assert isinstance(select.fromClause[0], ast.JoinExpr)


@pytest.mark.parametrize(
    "query",
    [
        "SELEC 1",
        "SELECT * FROM",
        "SELECT 'unterminated",
        "SELECT 1; SELECT (",
        "-- comment only",
        "/* comment only */",
        "; ; ;",
    ],
)
def test_invalid_or_missing_statement_raises_syntax_error(query: str) -> None:
    with pytest.raises(QuerySyntaxError):
        validate_syntax(query)


def test_multiple_statements_preserve_order() -> None:
    first, second = validate_syntax("SELECT 1; DELETE FROM users;")

    assert isinstance(first.stmt, ast.SelectStmt)
    assert isinstance(second.stmt, ast.DeleteStmt)


@pytest.mark.parametrize(
    ("query", "statement_type"),
    [
        ("INSERT INTO users (id) VALUES (1)", ast.InsertStmt),
        ("UPDATE users SET active = true", ast.UpdateStmt),
        ("DELETE FROM users", ast.DeleteStmt),
        ("CREATE TABLE users (id integer)", ast.CreateStmt),
    ],
)
def test_valid_non_select_syntax(query: str, statement_type: type[ast.Node]) -> None:
    (statement,) = validate_syntax(query)

    assert isinstance(statement.stmt, statement_type)


@pytest.mark.parametrize(
    "query", ["\x00SELECT 1", "SELECT 1\x00; DELETE FROM users", "SELECT 'a\x00b'"]
)
def test_nul_rejected_before_parsing(query: str) -> None:
    with patch("querypilot.queries.validation.parse_sql") as parse:
        with pytest.raises(QuerySyntaxError, match="NUL"):
            validate_syntax(query)
        parse.assert_not_called()
