import logging
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

logger = logging.getLogger(__name__)


class SourceProblem(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        fields: dict[str, str] | None = None,
        detected: str | None = None,
        reason: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.fields = fields
        self.detected = str(detected or "").lstrip(".") or None
        self.reason = reason or code
        logger.info(
            "source_rejected code=%s format=%s reason=%s",
            self.code,
            self.detected or "none",
            self.reason,
        )


class UrlRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=1, max_length=2000)


class AdvanceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    from_step: Literal[1, 2, 4]


class OcrVerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmed: Literal[True]
    acknowledged_issue_codes: list[str] = Field(default_factory=list, max_length=100)


class ExtractionEditOperation(BaseModel):
    model_config = ConfigDict(extra="allow")

    op: str = Field(min_length=1, max_length=40)
    block_id: str = Field(min_length=1, max_length=200)


class ExtractionEditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_revision: int = Field(ge=1)
    operations: list[ExtractionEditOperation] = Field(min_length=1, max_length=500)


class ExtractionConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmed: Literal[True]
    acknowledged_issue_codes: list[str] = Field(default_factory=list, max_length=100)


class ExtractionRevertRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: int = Field(ge=1)


class MetadataRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    values: dict[str, Any]
    mode: Literal["draft", "continue"]
    expected_updated_at: datetime
    confirm_new_service: bool = False
    confirm_new_office: bool = False
    confirm_absent: dict[str, bool] = Field(default_factory=dict)


class MetadataValues(BaseModel):
    model_config = ConfigDict(extra="allow")
