from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class LoginRequest(BaseModel):
    email: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=1, max_length=200)


class AdminUserResponse(BaseModel):
    id: str
    full_name: str
    email: str
    role: str


class DocumentUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=3, max_length=200)
    service_id: UUID
    office_code: str = Field(min_length=1, max_length=20)
    effective_date: date | None = None
    validity_until: date | None = None
    source_url: str | None = Field(default=None, max_length=2000)
    description: str | None = Field(default=None, max_length=500)
    expected_updated_at: datetime

    @field_validator("title")
    @classmethod
    def title_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Title is required.")
        return value.strip()

    @field_validator("office_code")
    @classmethod
    def office_code_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Office is required.")
        return value.strip()

    @field_validator("source_url")
    @classmethod
    def source_url_scheme(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            return None
        if not value.lower().startswith(("http://", "https://")):
            raise ValueError("Source URL must start with http:// or https://.")
        return value

    @model_validator(mode="after")
    def valid_date_range(self) -> "DocumentUpdateRequest":
        if (
            self.effective_date is not None
            and self.validity_until is not None
            and self.validity_until < self.effective_date
        ):
            raise ValueError("Valid until must be on or after the effective date.")
        return self
