from pydantic import BaseModel


class PingResponse(BaseModel):
    status: str
    server_time: str
    model_ready: bool
