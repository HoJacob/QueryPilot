# ok this file defines what we do with validated data
from uuid import uuid4

from querypilot.queries.schemas import (
    QuerySubmission,  # this auto checks our query from schemas.py
    QuerySubmissionResponse,
)
from querypilot.queries.validation import validate_syntax


# takes in QuerySubmission object and returns a QuerySubmisssionResponse
def submit_query(submission: QuerySubmission) -> QuerySubmissionResponse:
    # generate our requestID
    request_id = str(uuid4())

    validate_syntax(submission.query)

    return QuerySubmissionResponse(
        request_id=request_id,
        query=submission.query,
        status="received",
    )
