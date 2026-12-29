# this functino receivers our HTTP requests and maps it to our python functions
# Handles communication in both direction

from fastapi import APIRouter, HTTPException, Request

from querypilot.database.connection import DatabaseConnectionError
from querypilot.database.environments import UnknownEnvironmentError
from querypilot.database.semantic import (
    QueryAuthorizationError,
    QuerySemanticError,
)
from querypilot.queries.schemas import (
    QuerySubmission,
    QuerySubmissionResponse,
)
from querypilot.queries.service import submit_query
from querypilot.queries.validation import (
    QuerySafetyError,
    QuerySyntaxError,
)

router = APIRouter()


# whenever a post request is sent to /queries, FastAPI will call the
# function below this
@router.post("/queries")
def create_query(
    submission: QuerySubmission,
    request: Request,
) -> QuerySubmissionResponse:

    try:
        return submit_query(
            submission=submission,
            settings=request.app.state.settings,
            registry=request.app.state.environment_registry,
        )
    except QuerySyntaxError as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "INVALID_SQL_SYNTAX",
                "message": str(exc),
            },
        ) from exc
    except QuerySafetyError as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "UNSAFE_SQL",
                "message": str(exc),
            },
        ) from exc
    ### Unknown environment
    except UnknownEnvironmentError as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "UNKNOWN_ENVIRONMENT",
                "message": "The requested environment is unavailable.",
            },
        ) from exc

    ### Semantic validation failure
    except QuerySemanticError as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "INVALID_SQL_SEMANTICS",
                "message": (
                    "The query could not be resolved against the selected database."
                ),
            },
        ) from exc

    ### Unauthorized database access
    except QueryAuthorizationError as exc:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "UNAUTHORIZED_DATABASE_ACCESS",
                "message": "Access to a referenced database object is denied.",
            },
        ) from exc

    except DatabaseConnectionError as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "DATABASE_UNAVAILABLE",
                "message": ("The database environment is currently unavailable."),
            },
        ) from exc
