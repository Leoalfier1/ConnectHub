from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class SourceProblem(Exception):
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


class UrlRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=1, max_length=2000)


class AdvanceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    from_step: Literal[1, 2]


class MetadataRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    values: dict[str, Any]
    mode: Literal["draft", "continue"]
    expected_updated_at: datetime


class MetadataValues(BaseModel):
    model_config = ConfigDict(extra="allow")
