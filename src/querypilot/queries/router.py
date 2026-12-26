# this functino receivers our HTTP requests and maps it to our python functions
# Handles communication in both direction

from fastapi import APIRouter, HTTPException

from querypilot.queries.schemas import (
    QuerySubmission,
    QuerySubmissionResponse,
)
from querypilot.queries.service import submit_query
from querypilot.queries.validation import QuerySafetyError, QuerySyntaxError

router = APIRouter()


# whenever a post request is sent to /queries, FastAPI will call the
# function below this
@router.post("/queries")
def create_query(submission: QuerySubmission) -> QuerySubmissionResponse:
    try:
        return submit_query(submission)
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
