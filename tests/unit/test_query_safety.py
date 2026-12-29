"""FR-003 safety checks on the AST returned by FR-002."""

from unittest.mock import Mock, patch

import pytest
from pydantic import SecretStr

from querypilot.config import Settings
from querypilot.database.environments import build_environment_registry
from querypilot.database.semantic import validate_semantics
from querypilot.queries import service
from querypilot.queries.schemas import QuerySubmission
from querypilot.queries.validation import (
    QuerySafetyError,
    validate_safety,
    validate_syntax,
)


@pytest.mark.parametrize(
    "query",
    [
        "TABLE users",
        "SELECT 1",
        "SELECT * FROM users WHERE active",
        "SELECT u.id, sum(o.amount) FROM users u JOIN orders o ON o.user_id = u.id "
        "GROUP BY u.id HAVING count(*) > 1",
        "SELECT id FROM users WHERE id IN (SELECT user_id FROM orders)",
        "WITH active AS (SELECT id FROM users WHERE active) SELECT * FROM active",
        "SELECT 1 UNION ALL SELECT 2",
        "SELECT 'DELETE; pg_sleep(1)' /* FOR UPDATE */; -- SELECT 2",
    ],
)
def test_supported_select(query: str) -> None:
    validate_safety(validate_syntax(query))


def test_table_row_lock() -> None:
    statements = validate_syntax("TABLE users FOR UPDATE")

    with pytest.raises(QuerySafetyError, match="Row-locking"):
        validate_safety(statements)


@pytest.mark.parametrize(
    "expression",
    [
        "COUNT(*)",
        "sum(id)",
        "avg(id)",
        "min(id)",
        "max(id)",
        "abs(-1)",
        "round(1.2)",
        "ceil(1.2)",
        "floor(1.2)",
        "lower(name)",
        "upper(name)",
        "length(name)",
        "substring(name, 1)",
        "concat(name, '!')",
        "date_trunc('day', now())",
        "now()",
        "pg_catalog.count(*)",
        "pg_catalog.trim(name)",
        "pg_catalog.lower(name)",
        '"pg_catalog"."abs"(-1)',
    ],
)
def test_approved_function(expression: str) -> None:
    validate_safety(validate_syntax(f"SELECT {expression} FROM users"))


@pytest.mark.parametrize("query", ["SELECT 1; SELECT 2", "SELECT 1; DELETE FROM users"])
def test_multiple_statements(query: str) -> None:
    statements = validate_syntax(query)
    with pytest.raises(QuerySafetyError, match="one SQL statement"):
        validate_safety(statements)


@pytest.mark.parametrize(
    "query",
    [
        "INSERT INTO users VALUES (1)",
        "UPDATE users SET active = false",
        "DELETE FROM users",
        "MERGE INTO users u USING incoming i ON u.id = i.id WHEN MATCHED THEN DELETE",
        "CREATE TABLE users (id integer)",
        "DROP TABLE users",
        "COPY users TO STDOUT",
        "EXPLAIN ANALYZE SELECT 1",
        "CALL refresh_users()",
    ],
)
def test_non_select(query: str) -> None:
    statements = validate_syntax(query)
    with pytest.raises(QuerySafetyError, match="Only SELECT"):
        validate_safety(statements)


@pytest.mark.parametrize(
    "operation",
    [
        "INSERT INTO users VALUES (1) RETURNING id",
        "UPDATE users SET active = false RETURNING id",
        "DELETE FROM users RETURNING id",
        "MERGE INTO users u USING incoming i ON u.id = i.id WHEN MATCHED THEN DELETE",
    ],
)
def test_data_modifying_cte(operation: str) -> None:
    statements = validate_syntax(f"WITH changed AS ({operation}) SELECT 1")
    with pytest.raises(QuerySafetyError, match=operation.split()[0]):
        validate_safety(statements)


@pytest.mark.parametrize(
    "query",
    ["SELECT 1 INTO snapshot", "SELECT * INTO TEMP TABLE snapshot FROM users"],
)
def test_select_into(query: str) -> None:
    statements = validate_syntax(query)
    with pytest.raises(QuerySafetyError, match="SELECT INTO"):
        validate_safety(statements)


@pytest.mark.parametrize("strength", ["UPDATE", "NO KEY UPDATE", "SHARE", "KEY SHARE"])
@pytest.mark.parametrize("modifier", ["", " OF u NOWAIT", " SKIP LOCKED"])
def test_row_lock(strength: str, modifier: str) -> None:
    statements = validate_syntax(f"SELECT * FROM users u FOR {strength}{modifier}")
    with pytest.raises(QuerySafetyError, match="Row-locking"):
        validate_safety(statements)


def test_nested_row_lock() -> None:
    statements = validate_syntax("SELECT * FROM (SELECT * FROM users FOR UPDATE) u")
    with pytest.raises(QuerySafetyError, match="Row-locking"):
        validate_safety(statements)


@pytest.mark.parametrize(
    "query",
    [
        "SELECT pg_sleep(1)",
        "SELECT pg_catalog.nextval('seq')",
        "SELECT unknown_function()",
        'SELECT "LOWER"(name) FROM users',
        "SELECT lower(unknown_function())",
        "SELECT 1 WHERE EXISTS (SELECT pg_sleep(1))",
        "WITH c AS (SELECT pg_sleep(1)) SELECT 1",
        "SELECT 1 UNION ALL SELECT unknown_function()",
        "SELECT * FROM ROWS FROM (pg_sleep(1))",
        "SELECT count(*) FILTER (WHERE unknown_function()) FROM users",
        "SELECT sum(id) OVER (ORDER BY unknown_function()) FROM users",
        "SELECT CASE WHEN false THEN unknown_function() ELSE 1 END",
    ],
)
def test_unapproved_function(query: str) -> None:
    statements = validate_syntax(query)
    with pytest.raises(QuerySafetyError, match="not permitted"):
        validate_safety(statements)


@pytest.mark.parametrize(
    "function", ["public.lower", '"PG_CATALOG".lower', "db.pg_catalog.lower"]
)
def test_unapproved_qualification(function: str) -> None:
    statements = validate_syntax(f"SELECT {function}('text')")
    with pytest.raises(QuerySafetyError, match="outside pg_catalog"):
        validate_safety(statements)


def test_submission_reuses_syntax_tree(db_connect: Mock) -> None:
    settings = Settings(
        _env_file=None,
        auction_port=5434,
        auction_database="querypilot_test",
        reader_password=SecretStr("unit-only"),
    )
    registry = build_environment_registry(settings)
    submission = QuerySubmission(environment_id="auction", query="SELECT 1")
    statements = validate_syntax(submission.query)

    with (
        patch.object(service, "validate_syntax", return_value=statements) as parse,
        patch.object(service, "validate_safety", wraps=validate_safety) as check,
        patch.object(
            service, "validate_semantics", wraps=validate_semantics
        ) as semantic,
    ):
        service.submit_query(submission, settings, registry)
    semantic.assert_called_once_with(
        db_connect.return_value,
        submission.query,
        statements,
        registry.resolve("auction"),
    )
    assert semantic.call_args.args[2] is statements

    parse.assert_called_once_with(submission.query)
    check.assert_called_once()
    assert check.call_args.args[0] is statements


@pytest.mark.parametrize(
    "query", ["VALUES (1), (2)", "(VALUES (1))", "WITH t AS (SELECT 1) VALUES (2)"]
)
def test_standalone_values(query: str) -> None:
    with pytest.raises(QuerySafetyError, match="VALUES"):
        validate_safety(validate_syntax(query))


@pytest.mark.parametrize(
    "query",
    [
        "SELECT * FROM users",
        "SELECT * FROM (VALUES (1), (2)) AS t(id)",
        "WITH t(id) AS (VALUES (1)) SELECT * FROM t",
        "SELECT 1 UNION ALL VALUES (2)",
        "VALUES (1) INTERSECT SELECT 1",
        "SELECT 1 EXCEPT SELECT 2",
        "SELECT CAST('1' AS integer) + 2::integer * 3 WHERE 2 >= 1",
        "SELECT 1 OPERATOR(pg_catalog.=) ANY (SELECT 1)",
        "SELECT 1 OPERATOR(pg_catalog.+) 2 ORDER BY 1 USING OPERATOR(pg_catalog.<)",
    ],
)
def test_supported_select_constructs(query: str) -> None:
    validate_safety(validate_syntax(query))


@pytest.mark.parametrize(
    "query",
    [
        "SELECT * FROM users TABLESAMPLE SYSTEM (1)",
        "SELECT * FROM users TABLESAMPLE BERNOULLI (10) REPEATABLE (1)",
        "SELECT * FROM (SELECT * FROM users TABLESAMPLE custom (1)) AS t",
    ],
)
def test_tablesample(query: str) -> None:
    with pytest.raises(QuerySafetyError, match="TABLESAMPLE"):
        validate_safety(validate_syntax(query))


@pytest.mark.parametrize(
    "query",
    [
        "SELECT 1 OPERATOR(public.+) 2",
        'SELECT 1 OPERATOR("PG_CATALOG".=) 1',
        "SELECT OPERATOR(public.-) 1",
        "SELECT 1 OPERATOR(public.=) ANY (ARRAY[1])",
        "SELECT 1 OPERATOR(public.=) ALL (SELECT 1)",
        "SELECT id FROM users ORDER BY id USING OPERATOR(public.<)",
        "SELECT * FROM (VALUES (1 OPERATOR(public.+) 2)) AS t(id)",
    ],
)
def test_untrusted_operator(query: str) -> None:
    with pytest.raises(QuerySafetyError, match="Operators outside pg_catalog"):
        validate_safety(validate_syntax(query))


@pytest.mark.parametrize(
    "expression",
    [
        "trim(' x ')",
        "trim(both 'x' from 'xyx')",
        "trim(leading from ' x')",
        "trim(trailing from 'x ')",
        "pg_catalog.btrim(' x ')",
        "pg_catalog.ltrim(' x')",
        "pg_catalog.rtrim('x ')",
    ],
)
def test_catalog_trim(expression: str) -> None:
    validate_safety(validate_syntax(f"SELECT {expression}"))


@pytest.mark.parametrize(
    "expression",
    [
        "public.btrim(' x ')",
        "ltrim(' x')",
        "pg_catalog.custom_trim('x')",
        "trim(unknown_function())",
    ],
)
def test_trim_does_not_bypass_function_checks(expression: str) -> None:
    with pytest.raises(QuerySafetyError, match="Function"):
        validate_safety(validate_syntax(f"SELECT {expression}"))
