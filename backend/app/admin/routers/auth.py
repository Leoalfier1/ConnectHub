from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse

from app.admin import repository_admin
from app.admin.audit import write_audit
from app.admin.schemas import AdminUserResponse, LoginRequest
from app.admin.security import (
    admin_config_error,
    admin_http_exception,
    clear_admin_cookie,
    clear_admin_profile_cache,
    clear_failed_login,
    deny_jti,
    enforce_login_ip_limit,
    invalid_credentials_exception,
    is_email_locked,
    register_failed_login,
    require_admin,
    set_admin_cookie,
    too_many_attempts_exception,
    issue_admin_token,
)

router = APIRouter(prefix="/api/admin", tags=["admin-auth"])


def _failed_login(request: Request, locked: bool = False):
    write_audit(
        None,
        "login_failed",
        entity_type="session",
        summary="Administrator sign-in attempt failed.",
        request=request,
    )
    if locked:
        raise too_many_attempts_exception()
    raise invalid_credentials_exception()


@router.post("/auth/login")
def login(payload: LoginRequest, request: Request) -> JSONResponse:
    config_error = admin_config_error()
    if config_error is not None:
        raise admin_http_exception(503, "admin_not_configured", config_error)

    enforce_login_ip_limit(request)

    if is_email_locked(payload.email):
        _failed_login(request, locked=True)

    auth_user = repository_admin.authenticate_admin(payload.email, payload.password)
    profile = (
        repository_admin.get_admin_profile(auth_user["id"])
        if auth_user is not None
        else None
    )
    if (
        auth_user is None
        or profile is None
        or not profile.get("is_active")
        or not profile.get("full_name")
    ):
        locked = register_failed_login(payload.email)
        _failed_login(request, locked=locked)

    clear_failed_login(payload.email)
    token, claims = issue_admin_token(profile["user_id"])
    body = AdminUserResponse(
        id=profile["user_id"],
        full_name=profile["full_name"],
        email=auth_user["email"],
        role=profile["role"],
    ).model_dump()
    response = JSONResponse(content=body)
    set_admin_cookie(response, token, claims["exp"] - claims["iat"])
    write_audit(
        profile,
        "login",
        entity_type="session",
        summary="Administrator signed in.",
        request=request,
    )
    return response


@router.post("/auth/logout", status_code=204)
def logout(request: Request, admin: dict = Depends(require_admin)) -> Response:
    claims = request.state.admin_session
    deny_jti(claims["jti"], float(claims["exp"]))
    clear_admin_profile_cache(admin["user_id"])
    response = Response(status_code=204)
    clear_admin_cookie(response)
    write_audit(
        admin,
        "logout",
        entity_type="session",
        summary="Administrator signed out.",
        request=request,
    )
    return response


@router.get("/me", response_model=AdminUserResponse)
def me(request: Request, admin: dict = Depends(require_admin)) -> AdminUserResponse:
    email = repository_admin.get_auth_user_email(admin["user_id"]) or ""
    return AdminUserResponse(
        id=admin["user_id"],
        full_name=admin["full_name"],
        email=email,
        role=admin["role"],
    )
