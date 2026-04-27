from __future__ import annotations

from datetime import datetime, timezone

from authlib.integrations.starlette_client import OAuth
from fastapi import HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import GoogleConnection, PropertyConnection, User
from app.utils.security import encrypt_token

GOOGLE_SCOPES = [
    "openid",
    "email",
    "profile",
    "https://www.googleapis.com/auth/webmasters.readonly",
    "https://www.googleapis.com/auth/analytics.readonly",
]

settings = get_settings()
oauth = OAuth()
if settings.oauth_enabled:
    oauth.register(
        name="google",
        client_id=settings.google_client_id,
        client_secret=settings.google_client_secret,
        server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
        client_kwargs={
            "scope": " ".join(GOOGLE_SCOPES),
            "prompt": "consent",
            "access_type": "offline",
        },
    )


def get_current_user(request: Request, db: Session) -> User:
    user_id = request.session.get("user_id")
    if not user_id:
        raise HTTPException(status_code=401, detail="Authentication required")
    user = db.get(User, user_id)
    if user is None:
        request.session.clear()
        raise HTTPException(status_code=401, detail="Invalid session")
    return user


def get_optional_user(request: Request, db: Session) -> User | None:
    user_id = request.session.get("user_id")
    if not user_id:
        return None
    return db.get(User, user_id)


def save_google_token(db: Session, user: User, token: dict) -> GoogleConnection:
    connection = db.scalars(select(GoogleConnection).where(GoogleConnection.user_id == user.id)).first()
    if connection is None:
        connection = GoogleConnection(user_id=user.id)
    connection.access_token = token.get("access_token")
    if token.get("refresh_token"):
        connection.refresh_token_encrypted = encrypt_token(token["refresh_token"])
    connection.token_type = token.get("token_type")
    connection.scope = token.get("scope")
    expires_at = token.get("expires_at")
    connection.expires_at = datetime.fromtimestamp(expires_at, tz=timezone.utc) if expires_at else None
    db.add(connection)
    db.commit()
    db.refresh(connection)
    return connection


def ensure_demo_user(db: Session) -> User:
    user = db.scalars(select(User).where(User.email == "demo@example.com")).first()
    if user is None:
        user = User(email="demo@example.com", name="Demo User", google_subject="demo-user")
        db.add(user)
        db.commit()
        db.refresh(user)
    property_connection = db.scalars(select(PropertyConnection).where(PropertyConnection.user_id == user.id)).first()
    if property_connection is None:
        property_connection = PropertyConnection(
            user_id=user.id,
            name="Demo Property Pair",
            search_console_property="sc-domain:example.com",
            ga4_property_id="123456789",
            ga4_property_name="Example GA4",
        )
        db.add(property_connection)
        db.commit()
    return user
