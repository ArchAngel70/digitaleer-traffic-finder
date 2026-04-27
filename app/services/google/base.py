from __future__ import annotations

from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import GoogleConnection
from app.utils.security import decrypt_token, encrypt_token

GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"


class GoogleAuthError(RuntimeError):
    pass


class GoogleApiClient:
    def __init__(self, google_connection: GoogleConnection):
        self.google_connection = google_connection
        self.settings = get_settings()

    def _token_expired(self) -> bool:
        if not self.google_connection.expires_at:
            return False
        expires_at = self.google_connection.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        return expires_at <= datetime.now(timezone.utc)

    def ensure_access_token(self, db: Session) -> str:
        if self.google_connection.access_token and not self._token_expired():
            return self.google_connection.access_token

        refresh_token = decrypt_token(self.google_connection.refresh_token_encrypted)
        if not refresh_token:
            raise GoogleAuthError("Missing Google refresh token")
        if not self.settings.oauth_enabled:
            raise GoogleAuthError("Google OAuth credentials are not configured")

        response = httpx.post(
            GOOGLE_TOKEN_URL,
            data={
                "client_id": self.settings.google_client_id,
                "client_secret": self.settings.google_client_secret,
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
            },
            timeout=30,
        )
        response.raise_for_status()
        payload = response.json()
        self.google_connection.access_token = payload["access_token"]
        expires_in = int(payload.get("expires_in", 3600))
        self.google_connection.expires_at = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(seconds=expires_in)
        if payload.get("refresh_token"):
            self.google_connection.refresh_token_encrypted = encrypt_token(payload["refresh_token"])
        db.add(self.google_connection)
        db.commit()
        db.refresh(self.google_connection)
        return self.google_connection.access_token

    def client(self, db: Session) -> httpx.Client:
        token = self.ensure_access_token(db)
        return httpx.Client(headers={"Authorization": f"Bearer {token}"}, timeout=60)
