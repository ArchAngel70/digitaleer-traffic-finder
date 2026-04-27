from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.models.google_connection import GoogleConnection
from app.schemas.common import PropertyOption
from app.services.google.client import GoogleApiClient


@dataclass
class GA4Row:
    metric_date: date
    landing_page: str
    sessions: int
    page_views: int
    engaged_sessions: int


class GA4Service:
    def __init__(self, db: Session, connection: GoogleConnection):
        self.client = GoogleApiClient(db, connection)

    async def list_properties(self) -> list[PropertyOption]:
        payload = await self.client.get("https://analyticsadmin.googleapis.com/v1beta/accountSummaries")
        options: list[PropertyOption] = []
        for summary in payload.get("accountSummaries", []):
            for prop in summary.get("propertySummaries", []):
                options.append(PropertyOption(id=prop["property"].split("/")[-1], label=prop["displayName"]))
        return options

    async def fetch_page_daily_metrics(self, property_id: str, start_date: date, end_date: date) -> list[GA4Row]:
        payload = await self.client.post(
            f"https://analyticsdata.googleapis.com/v1beta/properties/{property_id}:runReport",
            {
                "dateRanges": [{"startDate": start_date.isoformat(), "endDate": end_date.isoformat()}],
                "dimensions": [{"name": "date"}, {"name": "landingPage"}, {"name": "sessionDefaultChannelGroup"}],
                "metrics": [{"name": "sessions"}, {"name": "screenPageViews"}, {"name": "engagedSessions"}],
                "dimensionFilter": {
                    "filter": {
                        "fieldName": "sessionDefaultChannelGroup",
                        "stringFilter": {"matchType": "EXACT", "value": "Organic Search"},
                    }
                },
                "limit": "100000",
            },
        )
        return self._parse_rows(payload.get("rows", []))

    @staticmethod
    def _parse_rows(rows: list[dict[str, Any]]) -> list[GA4Row]:
        parsed: list[GA4Row] = []
        for row in rows:
            dim_values = [value["value"] for value in row.get("dimensionValues", [])]
            metric_values = [value["value"] for value in row.get("metricValues", [])]
            raw_date, landing_page, _channel = dim_values
            parsed.append(
                GA4Row(
                    metric_date=datetime.strptime(raw_date, "%Y%m%d").date(),
                    landing_page=landing_page or "/",
                    sessions=int(metric_values[0]),
                    page_views=int(metric_values[1]),
                    engaged_sessions=int(metric_values[2]),
                )
            )
        return parsed
