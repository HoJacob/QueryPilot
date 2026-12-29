"""Check relation access and prepare the validated query without executing it."""

import psycopg
from pglast import ast
from pglast.visitors import Ancestor, Visitor
from psycopg import pq  # pq allows access to lower-level PostgreSQL functionality

from querypilot.database.environments import DatabaseEnvironment


# Define our custom exception
class QuerySemanticError(ValueError):
    """Raised when a query cannot be resolved against the database."""

    pass


class QueryAuthorizationError(ValueError):
    """Raised when a query references an unauthorized database object."""

    pass


# We have to check for CTEs, otherwise it will incorrectly fail this
# We dont want to account CTEs as tables even though SQL treats them as such
def _is_cte_reference(
    ancestors: Ancestor,
    node: ast.RangeVar,
) -> bool:
    if node.schemaname is not None:
        return False

    current: Ancestor | None = ancestors
    enclosing_cte: ast.CommonTableExpr | None = None

    while current is not None:
        parent = current.node

        if isinstance(parent, ast.CommonTableExpr):
            enclosing_cte = parent

        if isinstance(parent, ast.SelectStmt) and parent.withClause:
            clause = parent.withClause

            for cte in clause.ctes:
                if not clause.recursive and cte is enclosing_cte:
                    break

                if (
                    cte.ctename == node.relname
                ):  # founda. visible CTE with the same name as our relatino reference
                    return True

        current = current.parent

    return False


# our relation visitor this will travel the tree
# we really care about RangeVar this will tell us the table info
class RelationVisitor(Visitor):
    def __init__(self) -> None:
        self.relations: list[ast.RangeVar] = []

    def visit_RangeVar(
        self,
        ancestors: Ancestor,
        node: ast.RangeVar,
    ) -> None:
        if not _is_cte_reference(ancestors, node):
            self.relations.append(node)


# Referenced schema matches the schema designated by the selected environment
def _validate_schema_scope(
    relation: ast.RangeVar,
    environment: DatabaseEnvironment,
) -> None:
    if relation.catalogname is not None:
        raise QueryAuthorizationError("Database-qualified references are not permitted")

    if relation.schemaname is not None and relation.schemaname != environment.schema:
        raise QueryAuthorizationError(
            "Access outside the authorized schema is prohibited"
        )


def _validate_relation_access(
    connection: psycopg.Connection[tuple[object, ...]],
    relation: ast.RangeVar,
    environment: DatabaseEnvironment,
) -> None:
    _validate_schema_scope(relation, environment)

    # Retrieve the meetadata
    result = connection.execute(
        """
        SELECT
            n.nspname,
            c.relkind,
            pg_catalog.has_schema_privilege(n.oid, 'USAGE'),
            pg_catalog.has_table_privilege(c.oid, 'SELECT')
        FROM pg_catalog.pg_class AS c
        JOIN pg_catalog.pg_namespace AS n
            ON c.relnamespace = n.oid
        WHERE c.relname = %s
          AND (
              (%s::text IS NULL
               AND pg_catalog.pg_table_is_visible(c.oid))
              OR n.nspname = %s
          )
        """,
        (
            relation.relname,
            relation.schemaname,
            relation.schemaname,
        ),
    ).fetchone()

    if result is None:
        raise QuerySemanticError("Referenced relation does not exist")

    schema, relation_kind, can_use_schema, can_select = result

    if schema != environment.schema:
        raise QueryAuthorizationError("Relation is outside the authorized schema")

    if relation_kind != "r":
        raise QueryAuthorizationError("Only ordinary tables are supported")

    if not can_use_schema:
        raise QueryAuthorizationError("Access to this schema is prohibited")

    if not can_select:
        raise QueryAuthorizationError("SELECT permission denied for this table")


# Prepares the SQL statement for potential execution
def _prepare_query(
    connection: psycopg.Connection[tuple[object, ...]],
    query: str,  # this is og SQL submitted by user
) -> pq.abc.PGresult:  # return type
    return connection.pgconn.prepare(
        b"",
        query.encode(connection.info.encoding),
    )


# Validate results
def _check_result(
    result: pq.abc.PGresult,
    encoding: str,
) -> None:
    if result.status == pq.ExecStatus.COMMAND_OK:
        return

    # retrieve error
    error = psycopg.errors.error_from_result(result, encoding)
    if isinstance(error, psycopg.errors.InsufficientPrivilege):
        raise QueryAuthorizationError("Access denied during preparation") from error
    # PostgreSQL class 42 covers query resolution, class 22 invalid data
    # (including bad literals). Never send the server diagnostic to the API.
    if error.sqlstate and error.sqlstate.startswith(("42", "22", "0A")):
        raise QuerySemanticError("PostgreSQL could not resolve this query") from error
    raise error  # else we dont recognize still report error


# Ok now lets validate the semantic using both functions above
def validate_semantics(
    connection: psycopg.Connection[tuple[object, ...]],
    query: str,
    statements: tuple[ast.RawStmt, ...],
    environment: DatabaseEnvironment,
) -> None:
    visitor = RelationVisitor()
    visitor(statements)

    for relation in visitor.relations:
        _validate_relation_access(
            connection,
            relation,
            environment,
        )

    result = _prepare_query(connection, query)
    _check_result(result, connection.info.encoding)
