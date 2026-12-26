from pglast import ast, parse_sql
from pglast.parser import ParseError
from pglast.visitors import Ancestor, Visitor

# ok so we are going to return an AST that contains our SQL query
# we validate the syntax in FR002 then we pass the AST to FR003


# Define custom exceptions
class QuerySyntaxError(ValueError):
    pass


class QuerySafetyError(ValueError):
    pass


def validate_syntax(query: str) -> tuple[ast.RawStmt, ...]:
    if "\x00" in query:
        raise QuerySyntaxError("SQL must not contain NUL characters")

    try:
        statements = parse_sql(query)
    except ParseError as exc:
        raise QuerySyntaxError(str(exc)) from exc

    if not statements:
        raise QuerySyntaxError("Query must contain a SQL statement")

    return statements


# Allowed functions
ALLOWED_FUNCTIONS = frozenset(
    {
        "count",
        "sum",
        "avg",
        "min",
        "max",
        "abs",
        "round",
        "ceil",
        "floor",
        "lower",
        "upper",
        "length",
        "substring",
        "trim",
        "concat",
        "date_trunc",
        "now",
    }
)


# PostgreSQL rewrites TRIM syntax into explicitly qualified calls.
_CATALOG_TRIM_FUNCTIONS = frozenset({"btrim", "ltrim", "rtrim"})


# Reject custom operators
def _check_operator(parts: tuple[ast.String, ...] | None) -> None:
    if parts and len(parts) > 1 and (len(parts) != 2 or parts[0].sval != "pg_catalog"):
        raise QuerySafetyError("Operators outside pg_catalog are prohibited")


class SafetyVisitor(Visitor):
    def visit_InsertStmt(self, ancestors: Ancestor, node: ast.InsertStmt) -> None:
        raise QuerySafetyError("INSERT operations are prohibited")

    def visit_UpdateStmt(self, ancestors: Ancestor, node: ast.UpdateStmt) -> None:
        raise QuerySafetyError("UPDATE operations are prohibited")

    def visit_DeleteStmt(self, ancestors: Ancestor, node: ast.DeleteStmt) -> None:
        raise QuerySafetyError("DELETE operations are prohibited")

    def visit_MergeStmt(self, ancestors: Ancestor, node: ast.MergeStmt) -> None:
        raise QuerySafetyError("MERGE operations are prohibited")

    def visit_SelectStmt(self, ancestors: Ancestor, node: ast.SelectStmt) -> None:
        if node.intoClause is not None:
            raise QuerySafetyError("SELECT INTO is prohibited")

        if node.lockingClause:
            raise QuerySafetyError("Row-locking clauses are prohibited")

    def visit_RangeTableSample(
        self, ancestors: Ancestor, node: ast.RangeTableSample
    ) -> None:
        raise QuerySafetyError("TABLESAMPLE is prohibited")

    def visit_A_Expr(self, ancestors: Ancestor, node: ast.A_Expr) -> None:
        _check_operator(node.name)

    def visit_SubLink(self, ancestors: Ancestor, node: ast.SubLink) -> None:
        _check_operator(node.operName)

    def visit_SortBy(self, ancestors: Ancestor, node: ast.SortBy) -> None:
        _check_operator(node.useOp)

    def visit_FuncCall(self, ancestors: Ancestor, node: ast.FuncCall) -> None:
        parts = tuple(part.sval for part in node.funcname)

        if len(parts) == 1:
            function_name = parts[0]
        elif len(parts) == 2 and parts[0] == "pg_catalog":
            function_name = parts[1]
            if function_name in _CATALOG_TRIM_FUNCTIONS:
                return
        else:
            raise QuerySafetyError("Functions outside pg_catalog are prohibited")

        if function_name not in ALLOWED_FUNCTIONS:
            raise QuerySafetyError(f"Function '{function_name}' is not permitted")


def validate_safety(statements: tuple[ast.RawStmt, ...]) -> None:
    if len(statements) != 1:
        raise QuerySafetyError("Exactly one SQL statement is required")

    if not isinstance(statements[0].stmt, ast.SelectStmt):
        raise QuerySafetyError("Only SELECT statements are supported")

    if statements[0].stmt.valuesLists:
        raise QuerySafetyError("Standalone VALUES statements are prohibited")

    SafetyVisitor()(statements)
