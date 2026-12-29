# ok this file defines what we do with validated data,
# coordinates everything requried to fulfill order
from uuid import uuid4

import psycopg

from querypilot.config import Settings
from querypilot.database.connection import DatabaseConnectionError, open_connection
from querypilot.database.environments import EnvironmentRegistry
from querypilot.database.semantic import validate_semantics
from querypilot.queries.schemas import (
    QuerySubmission,  # this auto checks our query from schemas.py
    QuerySubmissionResponse,
)
from querypilot.queries.validation import validate_safety, validate_syntax


# takes in QuerySubmission object and returns a QuerySubmisssionResponse
def submit_query(
    submission: QuerySubmission,
    settings: Settings,
    registry: EnvironmentRegistry,
) -> QuerySubmissionResponse:
    # generate our requestID
    request_id = str(uuid4())

    # store the AST returned by validate syntax, then pass that to our safety
    statements = validate_syntax(submission.query)
    validate_safety(statements)

    # returns database object containing registered database location
    environment = registry.resolve(submission.environment_id)

    # Now connect to postgreSQL and validate semantics
    try:
        with open_connection(environment, settings) as connection:
            validate_semantics(connection, submission.query, statements, environment)
    except psycopg.Error as exc:
        # Includes lost sessions and timeouts after initial verification.
        raise DatabaseConnectionError("Database validation failed") from exc

    return QuerySubmissionResponse(
        request_id=request_id,
        environment_id=environment.environment_id,
        query=submission.query,
        status="received",
    )
