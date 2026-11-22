import re
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.services.constants import MAX_QUESTION_LENGTH, Language
from app.services.jobs import JobStatusValue, StepKey, StepState

TOTAL_STEPS = 4
LETTER_PATTERN = re.compile(r"[^\W\d_]", re.UNICODE)


class AskRequest(BaseModel):
    question: str
    ui_language: Language
    client_request_id: UUID | None = None

    @field_validator("question")
    @classmethod
    def normalize_question(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed or not LETTER_PATTERN.search(trimmed):
            raise ValueError("Please enter a question.")
        if len(trimmed) > MAX_QUESTION_LENGTH:
            raise ValueError(f"Question must be {MAX_QUESTION_LENGTH} characters or fewer.")
        return trimmed


class AskAcceptedResponse(BaseModel):
    job_id: str
    status: Literal["running"]


class AskUnsupportedResponse(BaseModel):
    status: Literal["unsupported"]
    reason_code: Literal["medical", "legal", "personal", "off_topic", "manipulation"]
    question: str
    detected_language: Language
    suggested_question_key: Literal["business_permit_requirements"]


AskResponse = Annotated[
    AskAcceptedResponse | AskUnsupportedResponse,
    Field(discriminator="status"),
]


class ServiceSummary(BaseModel):
    id: str
    name: str
    title: str


class OfficeInfo(BaseModel):
    name: str
    location: str


class FeeInfo(BaseModel):
    amount: str
    note: str


class AnswerContent(BaseModel):
    intro: str
    requirements: list[str]
    office: OfficeInfo
    fees: FeeInfo
    processing_time: str
    conditions: str


class SourceSummary(BaseModel):
    id: str
    title: str
    office: str
    status: Literal["approved"]
    is_sample: bool
    issue_date: str | None = None
    valid_until: str | None = None
    referenced_fields: list[str]
    description: str | None = None


class PortalInfo(BaseModel):
    name: str
    description: str
    url: str
    display_url: str


class SufficientResult(BaseModel):
    status: Literal["sufficient"]
    question: str
    detected_language: Language
    answer_language: Language
    language_fallback: bool
    service: ServiceSummary
    answer: AnswerContent
    is_sample: bool
    sources: list[SourceSummary]
    official_portal: PortalInfo | None = None
    checking_summary: dict[str, object]
    generated_at: str


class LocalizedLimitationText(BaseModel):
    headline: str
    explanation: str
    summary: str


class LimitationPayload(BaseModel):
    texts: dict[Language, LocalizedLimitationText]


class ReferralLink(BaseModel):
    key: Literal["directory", "contact"]
    url: str


class Referral(BaseModel):
    office_name: str
    location: str | None = None
    guidance: dict[Language, str]
    links: list[ReferralLink]
    is_default: bool


class InsufficientResult(BaseModel):
    status: Literal["insufficient"]
    reason_code: Literal[
        "no_service_match", "no_approved_documents", "missing_fields", "expired_source"
    ]
    missing_fields: list[str]
    question: str
    detected_language: Language
    answer_language: Language
    service: ServiceSummary | None = None
    requested_topics: list[str]
    limitation: LimitationPayload
    referral: Referral
    official_portal: PortalInfo | None = None
    checking_summary: dict[str, object]
    generated_at: str


AskResultResponse = Annotated[
    SufficientResult | InsufficientResult,
    Field(discriminator="status"),
]


class StepStatus(BaseModel):
    key: StepKey
    status: StepState


class JobStatusResponse(BaseModel):
    job_id: str
    status: JobStatusValue
    question: str
    ui_language: Language
    detected_language: Language | None = None
    current_step: int
    steps: list[StepStatus]
    progress: int
    error: str | None = None


class CancelResponse(BaseModel):
    status: Literal["cancelled"]
