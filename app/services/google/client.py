from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.google_connection import GoogleConnection
from app.utils.security import decrypt_text, encrypt_text


settings = get_settings()


class GoogleApiClient:
    def __init__(self, db: Session, connection: GoogleConnection):
        self.db = db
        self.connection = connection

    async def get(self, url: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=60) as client:
            response = await client.get(url, params=params, headers=await self._headers(client))
            response.raise_for_status()
            return response.json()

    async def post(self, url: str, json_body: dict[str, Any]) -> dict[str, Any]:
        async with httpx.AsyncClient(timeout=120) as client:
            response = await client.post(url, json=json_body, headers=await self._headers(client))
            response.raise_for_status()
            return response.json()

    async def _headers(self, client: httpx.AsyncClient) -> dict[str, str]:
        return {"Authorization": f"Bearer {await self._access_token(client)}"}

    async def _access_token(self, client: httpx.AsyncClient) -> str:
        now = datetime.now(timezone.utc)
        token_expiry = self._coerce_utc(self.connection.token_expiry)
        if self.connection.access_token and token_expiry and token_expiry > now + timedelta(minutes=5):
            return self.connection.access_token

        if not settings.google_oauth_enabled:
            raise HTTPException(status_code=400, detail="Google OAuth is not configured.")

        response = await client.post(
            "https://oauth2.googleapis.com/token",
            data={
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret,
                "grant_type": "refresh_token",
                "refresh_token": decrypt_text(self.connection.refresh_token_encrypted),
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        response.raise_for_status()
        payload = response.json()
        self.connection.access_token = payload["access_token"]
        self.connection.token_expiry = now + timedelta(seconds=int(payload.get("expires_in", 3600)))
        if payload.get("refresh_token"):
            self.connection.refresh_token_encrypted = encrypt_text(payload["refresh_token"])
        self.db.add(self.connection)
        self.db.commit()
        self.db.refresh(self.connection)
        return self.connection.access_token

    @staticmethod
    def _coerce_utc(value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)
