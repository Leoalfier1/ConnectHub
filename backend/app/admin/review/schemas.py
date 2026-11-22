from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ReviewProblem(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        fields: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.fields = fields


class SubmitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str | None = Field(default=None, max_length=2000)
    expected_updated_at: datetime


class DecisionField(BaseModel):
    model_config = ConfigDict(extra="allow")

    field_key: str = Field(min_length=1, max_length=50)
    value: object = None
    evidence_chunk_id: str | None = None
    service_id: str | None = None


class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["approved", "changes_requested", "rejected"]
    note: str | None = Field(default=None, max_length=2000)
    expected_updated_at: datetime
    fields: list[DecisionField] | None = None
