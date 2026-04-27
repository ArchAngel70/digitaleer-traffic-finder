from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Callable
from urllib.parse import quote

from sqlalchemy.orm import Session

from app.models.google_connection import GoogleConnection
from app.schemas.common import PropertyOption
from app.services.google.client import GoogleApiClient


@dataclass
class SearchConsoleRow:
    metric_date: date
    page_url: str
    clicks: int
    impressions: int
    ctr: Decimal
    position: Decimal


@dataclass
class SearchConsoleQueryRow:
    metric_date: date
    page_url: str
    query: str
    clicks: int
    impressions: int
    ctr: Decimal
    position: Decimal


class SearchConsoleService:
    def __init__(self, db: Session, connection: GoogleConnection):
        self.client = GoogleApiClient(db, connection)

    async def list_properties(self) -> list[PropertyOption]:
        payload = await self.client.get("https://www.googleapis.com/webmasters/v3/sites")
        entries = payload.get("siteEntry", [])
        return [PropertyOption(id=item["siteUrl"], label=item["siteUrl"]) for item in entries]

    async def fetch_page_daily_metrics(
        self,
        property_id: str,
        start_date: date,
        end_date: date,
        progress_callback: Callable[[int, int], None] | None = None,
    ) -> list[SearchConsoleRow]:
        rows: list[SearchConsoleRow] = []
        start_row = 0
        page_size = 25000
        encoded_property_id = quote(property_id, safe="")
        batch_number = 0
        while True:
            payload = await self.client.post(
                f"https://www.googleapis.com/webmasters/v3/sites/{encoded_property_id}/searchAnalytics/query",
                {
                    "startDate": start_date.isoformat(),
                    "endDate": end_date.isoformat(),
                    "dimensions": ["page", "date"],
                    "rowLimit": page_size,
                    "startRow": start_row,
                },
            )
            batch = payload.get("rows", [])
            if not batch:
                break
            rows.extend(self._parse_rows(batch))
            batch_number += 1
            if progress_callback:
                progress_callback(len(rows), batch_number)
            if len(batch) < page_size:
                break
            start_row += page_size
        return rows

    async def fetch_page_query_daily_metrics(
        self,
        property_id: str,
        start_date: date,
        end_date: date,
        progress_callback: Callable[[int, int], None] | None = None,
    ) -> list[SearchConsoleQueryRow]:
        rows: list[SearchConsoleQueryRow] = []
        start_row = 0
        page_size = 25000
        encoded_property_id = quote(property_id, safe="")
        batch_number = 0
        while True:
            payload = await self.client.post(
                f"https://www.googleapis.com/webmasters/v3/sites/{encoded_property_id}/searchAnalytics/query",
                {
                    "startDate": start_date.isoformat(),
                    "endDate": end_date.isoformat(),
                    "dimensions": ["page", "query", "date"],
                    "rowLimit": page_size,
                    "startRow": start_row,
                },
            )
            batch = payload.get("rows", [])
            if not batch:
                break
            rows.extend(self._parse_query_rows(batch))
            batch_number += 1
            if progress_callback:
                progress_callback(len(rows), batch_number)
            if len(batch) < page_size:
                break
            start_row += page_size
        return rows

    @staticmethod
    def _parse_rows(rows: list[dict[str, Any]]) -> list[SearchConsoleRow]:
        parsed: list[SearchConsoleRow] = []
        for row in rows:
            page_url, raw_date = row["keys"]
            parsed.append(
                SearchConsoleRow(
                    metric_date=date.fromisoformat(raw_date),
                    page_url=page_url,
                    clicks=int(row.get("clicks", 0)),
                    impressions=int(row.get("impressions", 0)),
                    ctr=Decimal(str(row.get("ctr", 0))),
                    position=Decimal(str(row.get("position", 0))),
                )
            )
        return parsed

    @staticmethod
    def _parse_query_rows(rows: list[dict[str, Any]]) -> list[SearchConsoleQueryRow]:
        parsed: list[SearchConsoleQueryRow] = []
        for row in rows:
            page_url, query, raw_date = row["keys"]
            parsed.append(
                SearchConsoleQueryRow(
                    metric_date=date.fromisoformat(raw_date),
                    page_url=page_url,
                    query=query,
                    clicks=int(row.get("clicks", 0)),
                    impressions=int(row.get("impressions", 0)),
                    ctr=Decimal(str(row.get("ctr", 0))),
                    position=Decimal(str(row.get("position", 0))),
                )
            )
        return parsed
