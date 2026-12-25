"""Things endpoints ask for. Tests replace them with app.dependency_overrides."""

import ipaddress
from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import Settings
from app.core.context import request_id_var
from app.core.exceptions import AuthenticationError
from app.db.database import Database
from app.rag.ollama import Ollama
from app.security.principal import Caller, Principal
from app.security.tokens import NOT_AUTHENTICATED
from app.services import auth

ReadinessChecks = dict[str, Callable[[], bool]]

# Also gives Swagger UI its "Authorize" button
bearer = HTTPBearer(auto_error=False, description="The access_token from /auth/login")


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_database(request: Request) -> Database:
    return request.app.state.database


def get_models(request: Request) -> Ollama:
    return request.app.state.models


ModelsDep = Annotated[Ollama, Depends(get_models)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
DatabaseDep = Annotated[Database, Depends(get_database)]


def get_caller(request: Request) -> Caller:
    try:
        ip = str(ipaddress.ip_address(request.client.host)) if request.client else None
    except ValueError:
        ip = None
    request_id = request_id_var.get()
    agent = request.headers.get("user-agent", "").replace("\x00", "")[:200]
    return Caller(
        request_id=UUID(request_id) if request_id else None, ip=ip, user_agent=agent or None
    )


CallerDep = Annotated[Caller, Depends(get_caller)]


def get_principal(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    database: DatabaseDep,
    settings: SettingsDep,
    caller: CallerDep,
) -> Principal:
    """Require a valid access token. Endpoints that depend on this are not public."""
    if credentials is None:
        raise AuthenticationError(NOT_AUTHENTICATED)
    who = auth.authenticate(database, settings, credentials.credentials, caller)
    # For the request log
    request.state.user_id = who.user_id
    request.state.organization_id = who.organization_id
    return who


PrincipalDep = Annotated[Principal, Depends(get_principal)]


def get_readiness_checks(database: DatabaseDep) -> ReadinessChecks:
    """One entry for each external dependency."""
    return {"database": database.ping}


ReadinessChecksDep = Annotated[ReadinessChecks, Depends(get_readiness_checks)]
