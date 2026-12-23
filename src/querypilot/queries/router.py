# this functino receivers our HTTP requests and maps it to our python functions
# Handles communication in both direction

from fastapi import APIRouter

from querypilot.queries.schemas import (
    QuerySubmission,
    QuerySubmissionResponse,
)
from querypilot.queries.service import submit_query

router = APIRouter()


# whenever a post request is sent to /queries, FastAPI will call the
# function below this
@router.post("/queries")
def create_query(submission: QuerySubmission) -> QuerySubmissionResponse:
    return submit_query(submission)
