"""Registration, sign-in and sessions."""

from uuid import UUID

from fastapi import APIRouter, Cookie, Header, Request, Response

from app.api.dependencies import CallerDep, DatabaseDep, PrincipalDep, SettingsDep
from app.api.v1.prefix import PREFIX
from app.core.config import Settings
from app.core.exceptions import ForbiddenError
from app.schemas.auth import (
    AccessToken,
    CurrentUser,
    LoginRequest,
    PasswordChangeRequest,
    Registered,
    RegisterRequest,
    SessionInfo,
)
from app.schemas.errors import error_docs
from app.services import auth as service

AUTH_PATH = f"{PREFIX}/auth"
REFRESH_COOKIE = "nexus_refresh"
CSRF_COOKIE = "nexus_csrf"

router = APIRouter(prefix=AUTH_PATH, tags=["auth"], responses=error_docs(413, 422))


def set_cookies(response: Response, settings: Settings, issued: service.IssuedTokens) -> None:
    # Secure means HTTPS only. Development runs on plain HTTP on localhost
    secure = not settings.is_development
    common = {"max_age": issued.refresh_max_age, "secure": secure, "samesite": "strict"}
    response.set_cookie(
        REFRESH_COOKIE, issued.refresh_token, path=AUTH_PATH, httponly=True, **common
    )
    # Readable by the page, which must send it back in the X-CSRF-Token header
    response.set_cookie(CSRF_COOKIE, issued.csrf_token, path="/", httponly=False, **common)
    response.headers["Cache-Control"] = "no-store"


def clear_cookies(response: Response) -> None:
    response.delete_cookie(REFRESH_COOKIE, path=AUTH_PATH)
    response.delete_cookie(CSRF_COOKIE, path="/")


def check_cookie_request(
    request: Request, settings: Settings, header: str | None, cookie: str | None
) -> None:
    """Cookies are sent automatically, so also demand proof that our own page is asking."""
    origin = request.headers.get("origin")
    own = f"{request.url.scheme}://{request.headers.get('host', '')}"
    if origin is None or (origin != own and origin not in settings.allowed_origins):
        raise ForbiddenError("This origin is not allowed.")
    if not header or header != cookie:
        raise ForbiddenError("The CSRF token is missing or wrong.")


@router.post("/register", status_code=201, responses=error_docs(409, 429))
def register(body: RegisterRequest, database: DatabaseDep, caller: CallerDep) -> Registered:
    """Create an organization. The person registering becomes its admin."""
    user_id, organization_id = service.register(
        database, body.organization_name, body.email, body.password, caller
    )
    return Registered(user_id=user_id, organization_id=organization_id, role="admin")


@router.post("/login", responses=error_docs(401, 429))
def login(
    body: LoginRequest,
    response: Response,
    database: DatabaseDep,
    settings: SettingsDep,
    caller: CallerDep,
) -> AccessToken:
    issued = service.login(database, settings, body.email, body.password, caller)
    set_cookies(response, settings, issued)
    return AccessToken(access_token=issued.access_token, expires_in=issued.expires_in)


@router.post("/refresh", responses=error_docs(401, 403))
def refresh(
    request: Request,
    response: Response,
    database: DatabaseDep,
    settings: SettingsDep,
    caller: CallerDep,
    nexus_refresh: str | None = Cookie(default=None),
    nexus_csrf: str | None = Cookie(default=None),
    x_csrf_token: str | None = Header(default=None),
) -> AccessToken:
    """Get a new access token. The refresh token is replaced each time."""
    check_cookie_request(request, settings, x_csrf_token, nexus_csrf)
    issued = service.refresh(database, settings, nexus_refresh, x_csrf_token, caller)
    set_cookies(response, settings, issued)
    return AccessToken(access_token=issued.access_token, expires_in=issued.expires_in)


@router.post("/logout", status_code=204, responses=error_docs(401, 403))
def logout(
    request: Request,
    response: Response,
    database: DatabaseDep,
    settings: SettingsDep,
    caller: CallerDep,
    nexus_refresh: str | None = Cookie(default=None),
    nexus_csrf: str | None = Cookie(default=None),
    x_csrf_token: str | None = Header(default=None),
) -> None:
    check_cookie_request(request, settings, x_csrf_token, nexus_csrf)
    service.logout(database, nexus_refresh, x_csrf_token, caller)
    clear_cookies(response)


@router.get("/me", responses=error_docs(401))
def me(who: PrincipalDep) -> CurrentUser:
    return CurrentUser(
        user_id=who.user_id,
        email=who.email,
        organization_id=who.organization_id,
        role=who.role.stored,
    )


@router.get("/sessions", responses=error_docs(401))
def sessions(who: PrincipalDep, database: DatabaseDep) -> list[SessionInfo]:
    return [
        SessionInfo(
            id=item.id,
            created_at=item.created_at,
            user_agent=item.user_agent,
            current=item.id == who.session_id,
        )
        for item in service.list_sessions(database, who)
    ]


@router.delete("/sessions/{session_id}", status_code=204, responses=error_docs(401, 404))
def revoke_session(session_id: UUID, who: PrincipalDep, database: DatabaseDep) -> None:
    service.revoke_session(database, who, session_id)


@router.post("/password", status_code=204, responses=error_docs(401, 429))
def change_password(body: PasswordChangeRequest, who: PrincipalDep, database: DatabaseDep) -> None:
    service.change_password(database, who, body.current_password, body.new_password)
