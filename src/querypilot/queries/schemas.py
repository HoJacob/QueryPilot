# ok so this file will define the expected structure of our data
# A query submission must contain these fields and their values must be so and so
# Contract between frontend and backend

from typing import Literal

from pydantic import (
    BaseModel,
    field_validator,
)  # pydantic is a built in class that provides validation functions


class QuerySubmission(BaseModel):
    query: str

    # reject empty and whitespace-only queries
    @field_validator("query")
    @classmethod
    def validate_query(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Query must not be empty")
        return value


# define our response model
class QuerySubmissionResponse(BaseModel):
    request_id: str
    query: str
    status: Literal["received"]
