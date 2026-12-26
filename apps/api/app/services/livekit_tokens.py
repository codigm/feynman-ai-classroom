"""LiveKit WebRTC access-token minting with clean browser fallback when unconfigured."""

from datetime import UTC, datetime, timedelta
from typing import Literal

import jwt
from pydantic import BaseModel

from app.core.auth import CurrentUser
from app.core.config import Settings


class LiveKitTokenResult(BaseModel):
    """Connection descriptor returned to the Next.js WebRTC voice client."""

    mode: Literal["livekit", "browser_fallback"]
    livekit_url: str | None
    token: str | None
    room_name: str
    can_publish: bool


def mint_room_token(
    settings: Settings,
    session_id: str,
    user: CurrentUser,
    *,
    can_publish: bool,
    ttl_minutes: int = 120,
) -> LiveKitTokenResult:
    """Mint an HS256 LiveKit JWT if credentials are configured, else signal browser fallback."""
    if not (settings.livekit_url and settings.livekit_api_key and settings.livekit_api_secret):
        return LiveKitTokenResult(
            mode="browser_fallback",
            livekit_url=None,
            token=None,
            room_name=session_id,
            can_publish=can_publish,
        )

    now = datetime.now(UTC)
    claims = {
        "iss": settings.livekit_api_key,
        "sub": user.user_id,
        "name": user.user_id,
        "nbf": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=ttl_minutes)).timestamp()),
        "metadata": f'{{"workspace_id":"{user.workspace_id}","role":"{user.role.value}"}}',
        "video": {
            "roomJoin": True,
            "room": session_id,
            "canPublish": can_publish,
            "canSubscribe": True,
            "canPublishData": True,
        },
    }
    encoded = jwt.encode(claims, settings.livekit_api_secret, algorithm="HS256")
    return LiveKitTokenResult(
        mode="livekit",
        livekit_url=settings.livekit_url,
        token=encoded,
        room_name=session_id,
        can_publish=can_publish,
    )
