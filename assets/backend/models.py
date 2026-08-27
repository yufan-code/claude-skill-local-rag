from pydantic import BaseModel, Field, field_validator
from .config import DEFAULT_TOP_K, MAX_TOP_K

class SearchRequest(BaseModel):
    query: str
    limit: int = Field(DEFAULT_TOP_K, ge=1, le=MAX_TOP_K)

    @field_validator("query")
    @classmethod
    def query_not_blank(cls, value):
        if not value.strip():
            raise ValueError("query 不可空白")
        return value.strip()

class AskRequest(SearchRequest):
    stream: bool = True
