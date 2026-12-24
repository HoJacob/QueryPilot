from pglast import ast, parse_sql
from pglast.parser import ParseError

# ok so we are going to return an AST that contains our SQL query
# we validate the syntax in FR002 then we pass the AST to FR003


class QuerySyntaxError(ValueError):
    pass


def validate_syntax(query: str) -> tuple[ast.RawStmt, ...]:
    try:
        statements = parse_sql(query)
    except ParseError as exc:
        raise QuerySyntaxError(str(exc)) from exc

    if not statements:
        raise QuerySyntaxError("Query must contain a SQL statement")

    return statements
