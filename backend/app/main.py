from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.admin.indexing import router as admin_indexing
from app.admin.repository import router as admin_repository
from app.admin.review import router as admin_review
from app.admin.routers import auth as admin_auth, dashboard as admin_dashboard, documents as admin_documents
from app.admin.sources import router as admin_sources
from app.admin.security import ADMIN_ALLOWED_ORIGINS, MUTATING_METHODS, csrf_failure
from app.db import supabase
from app.routers import ask, home, sources, system, voice_events

app = FastAPI(title="ConnectHub API")


@app.middleware("http")
async def admin_request_policy(request: Request, call_next):
    if request.url.path.startswith("/api/admin") and request.method in MUTATING_METHODS:
        failure = csrf_failure(request)
        if failure is not None:
            return failure
    response = await call_next(request)
    if request.url.path.startswith("/api/admin"):
        response.headers["Cache-Control"] = "no-store"
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=list(ADMIN_ALLOWED_ORIGINS),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["Content-Type", "X-Requested-With"],
)


app.include_router(home.router)
app.include_router(ask.router)
app.include_router(sources.router)
app.include_router(system.router)
app.include_router(voice_events.router)
app.include_router(admin_auth.router)
app.include_router(admin_dashboard.router)
app.include_router(admin_documents.router)
app.include_router(admin_sources.router)
app.include_router(admin_indexing.router)
app.include_router(admin_review.router)
app.include_router(admin_repository.router)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = exc.errors()
    messages: list[str] = []
    for error in errors:
        message = str(error.get("msg", "Invalid request."))
        if message.startswith("Value error, "):
            message = message.removeprefix("Value error, ")
        messages.append(message)

    if request.url.path.startswith("/api/admin"):
        return JSONResponse(
            status_code=422,
            content={
                "detail": {
                    "code": "invalid_query",
                    "message": messages[0] if messages else "Invalid request.",
                }
            },
        )

    if request.url.path == "/api/ask":
        question_errors = [
            error for error in errors if error.get("loc") and error["loc"][-1] == "question"
        ]
        if any("characters or fewer" in str(error.get("msg", "")) for error in question_errors):
            code = "question_too_long"
            message = "Question must be 500 characters or fewer."
        elif any("Please enter a question." in str(error.get("msg", "")) for error in question_errors):
            code = "empty_question"
            message = "Please enter a question."
        else:
            code = "invalid_request"
            message = messages[0] if messages else "Invalid request."
        return JSONResponse(
            status_code=422,
            content={"detail": {"code": code, "message": message}},
        )

    detail: str | list[str] = messages[0] if len(messages) == 1 else messages or "Invalid request."
    return JSONResponse(status_code=422, content={"detail": detail})


@app.get("/health")
def health():
    supabase.table("services").select("id").limit(1).execute()
    return {"status": "ok", "database": "connected"}