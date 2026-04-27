from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from authlib.integrations.starlette_client import OAuth
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.requests import Request

from app.config import get_settings
from app.models.google_connection import GoogleConnection
from app.models.user import User
from app.utils.security import encrypt_text


GOOGLE_SCOPES = [
    "openid",
    "email",
    "profile",
    "https://www.googleapis.com/auth/webmasters.readonly",
    "https://www.googleapis.com/auth/analytics.readonly",
]

settings = get_settings()
oauth = OAuth()
if settings.google_oauth_enabled:
    oauth.register(
        name="google",
        server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
        client_id=settings.google_client_id,
        client_secret=settings.google_client_secret,
        client_kwargs={"scope": " ".join(GOOGLE_SCOPES)},
    )


async def start_google_oauth(request: Request):
    if not settings.google_oauth_enabled:
        raise HTTPException(status_code=400, detail="Google OAuth is not configured.")
    return await oauth.google.authorize_redirect(
        request,
        settings.google_redirect_uri,
        access_type="offline",
        prompt="consent",
        include_granted_scopes="true",
    )


async def complete_google_oauth(request: Request, db: Session) -> User:
    if not settings.google_oauth_enabled:
        raise HTTPException(status_code=400, detail="Google OAuth is not configured.")

    token = await oauth.google.authorize_access_token(request)
    user_info: dict[str, Any] = token.get("userinfo") or await oauth.google.userinfo(token=token)
    user = db.scalar(select(User).where(User.google_subject == user_info["sub"]))
    if not user:
        user = User(email=user_info["email"], google_subject=user_info["sub"], full_name=user_info.get("name"))
        db.add(user)
        db.flush()
    else:
        user.email = user_info["email"]
        user.full_name = user_info.get("name")

    refresh_token = token.get("refresh_token")
    connection = db.scalar(select(GoogleConnection).where(GoogleConnection.user_id == user.id))
    if not connection:
        if not refresh_token:
            raise HTTPException(status_code=400, detail="Google did not return a refresh token.")
        connection = GoogleConnection(
            user_id=user.id,
            google_account_email=user.email,
            access_token=token.get("access_token"),
            refresh_token_encrypted=encrypt_text(refresh_token),
            token_uri="https://oauth2.googleapis.com/token",
            scopes=" ".join(token.get("scope", "").split()) or " ".join(GOOGLE_SCOPES),
            token_expiry=_parse_expiry(token),
        )
        db.add(connection)
    else:
        connection.google_account_email = user.email
        connection.access_token = token.get("access_token")
        connection.scopes = " ".join(token.get("scope", "").split()) or connection.scopes
        connection.token_uri = "https://oauth2.googleapis.com/token"
        connection.token_expiry = _parse_expiry(token)
        if refresh_token:
            connection.refresh_token_encrypted = encrypt_text(refresh_token)

    db.commit()
    db.refresh(user)
    return user


def _parse_expiry(token: dict[str, Any]) -> datetime | None:
    expires_at = token.get("expires_at")
    if not expires_at:
        return None
    return datetime.fromtimestamp(expires_at, tz=timezone.utc)
