from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class RepositoryPublishRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_token: str = Field(min_length=1, max_length=128)
    client_request_id: UUID
