from datetime import datetime, timezone

from fastapi import APIRouter, Request, Response

from app.schemas.system import PingResponse
from app.services.query_embedder import model_ready
from app.services.rate_limit import enforce_ping_rate_limit

router = APIRouter(prefix="/api", tags=["system"])


def ping_response(response: Response) -> PingResponse:
    response.headers["Cache-Control"] = "no-store"
    return PingResponse(
        status="ok",
        server_time=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        model_ready=model_ready(),
    )


@router.api_route("/ping", methods=["GET", "HEAD"], response_model=PingResponse)
def ping(request: Request, response: Response) -> PingResponse:
    enforce_ping_rate_limit(request)
    return ping_response(response)
