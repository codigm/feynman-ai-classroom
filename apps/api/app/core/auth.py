"""Clerk JWT verification, Role-Based Access Control (RBAC), and explicit dev mode auth."""

import asyncio
import re
from collections.abc import Callable, Coroutine
from enum import StrEnum
from functools import lru_cache
from typing import Any

import jwt
from fastapi import Depends, HTTPException, Request, WebSocket, status
from jwt import PyJWKClient
from pydantic import BaseModel

from app.core.config import Settings, get_settings


class Role(StrEnum):
    TEACHER = "teacher"
    STUDENT = "student"
    PEER_STUDENT = "peer_student"


class CurrentUser(BaseModel):
    """Authenticated principal scoped to a specific tenant workspace."""

    user_id: str
    workspace_id: str
    role: Role
    email: str = ""


_GUEST_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{8,64}$")


@lru_cache(maxsize=4)
def _get_jwks_client(jwks_url: str) -> PyJWKClient:
    return PyJWKClient(jwks_url)


def _parse_role(raw_role: str | None) -> Role:
    try:
        return Role((raw_role or Role.TEACHER).lower())
    except ValueError:
        return Role.STUDENT


async def _decode_clerk_jwt(token: str, settings: Settings) -> CurrentUser:
    if not settings.clerk_jwks_url:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Clerk JWKS URL is not configured",
        )
    client = _get_jwks_client(settings.clerk_jwks_url)
    try:
        signing_key = await asyncio.to_thread(client.get_signing_key_from_jwt, token)
        decode_kwargs: dict[str, Any] = {
            "algorithms": ["RS256"],
            "options": {"verify_aud": False},
        }
        if settings.clerk_issuer:
            decode_kwargs["issuer"] = settings.clerk_issuer
        claims: dict[str, Any] = jwt.decode(token, signing_key.key, **decode_kwargs)
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token",
        ) from exc

    user_id = str(claims.get("sub") or "")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing subject claim",
        )

    public_meta = claims.get("public_metadata") or {}
    workspace_id = str(claims.get("org_id") or claims.get("workspace_id") or f"ws_{user_id}")
    role = _parse_role(str(claims.get("org_role") or public_meta.get("role") or Role.TEACHER))
    email = str(claims.get("email") or "")
    return CurrentUser(user_id=user_id, workspace_id=workspace_id, role=role, email=email)


def _extract_dev_user(
    headers: Any,
    query_params: Any,
) -> CurrentUser:
    user_id = headers.get("x-dev-user-id") or query_params.get("dev_user_id") or "dev-user-1"
    workspace_id = (
        headers.get("x-dev-workspace-id")
        or query_params.get("dev_workspace_id")
        or "dev-workspace-1"
    )
    role_raw = headers.get("x-dev-role") or query_params.get("dev_role") or Role.TEACHER
    return CurrentUser(
        user_id=str(user_id),
        workspace_id=str(workspace_id),
        role=_parse_role(str(role_raw)),
        email=f"{user_id}@local.dev",
    )


async def resolve_principal(
    auth_header: str | None,
    headers: Any,
    query_params: Any,
    settings: Settings,
) -> CurrentUser:
    """Resolve authenticated CurrentUser from Clerk JWT or explicit non-prod dev bypass."""
    if auth_header and auth_header.lower().startswith("bearer "):
        token = auth_header.split(" ", maxsplit=1)[1].strip()
        return await _decode_clerk_jwt(token, settings)

    token_param = query_params.get("token")
    if token_param:
        return await _decode_clerk_jwt(str(token_param), settings)

    if settings.guest_mode_enabled:
        raw_guest = str(
            headers.get("x-guest-id") or query_params.get("guest_id") or ""
        ).strip()
        if _GUEST_ID_RE.fullmatch(raw_guest):
            return CurrentUser(
                user_id=f"guest_{raw_guest}",
                workspace_id=f"ws_guest_{raw_guest}",
                role=Role.TEACHER,
                email=f"guest_{raw_guest[:8]}@guest.local",
            )

    if settings.auth_dev_bypass and settings.app_env.lower() != "production":
        return _extract_dev_user(headers, query_params)

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication credentials required",
    )


async def get_current_user(
    request: Request,
    settings: Settings = Depends(get_settings),  # noqa: B008
) -> CurrentUser:
    """FastAPI dependency returning the authenticated user and workspace context."""
    return await resolve_principal(
        auth_header=request.headers.get("authorization"),
        headers=request.headers,
        query_params=request.query_params,
        settings=settings,
    )


async def get_ws_user(
    websocket: WebSocket,
    settings: Settings,
) -> CurrentUser:
    """Resolve WebSocket principal from token query param or dev headers."""
    return await resolve_principal(
        auth_header=websocket.headers.get("authorization"),
        headers=websocket.headers,
        query_params=websocket.query_params,
        settings=settings,
    )


def require_roles(
    *allowed: Role,
) -> Callable[[CurrentUser], Coroutine[Any, Any, CurrentUser]]:
    """Dependency factory enforcing RBAC role membership."""

    async def _guard(
        user: CurrentUser = Depends(get_current_user),  # noqa: B008
    ) -> CurrentUser:
        if user.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.role}' is not permitted for this operation",
            )
        return user

    return _guard


def ensure_session_active(session: Any) -> None:
    """Reject live room operations once a session has been evaluated and completed."""
    if getattr(session, "status", None) == "completed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Session is completed and its live classroom runtime is closed.",
        )
