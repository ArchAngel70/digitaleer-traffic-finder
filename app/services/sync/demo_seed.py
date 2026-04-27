from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy.exc import IntegrityError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.google_connection import GoogleConnection
from app.models.page_daily_metric import PageDailyMetric
from app.models.property_connection import PropertyConnection
from app.models.user import User
from app.utils.security import encrypt_text


DEMO_PAGES = [
    "/blog/seo-audit",
    "/blog/content-refresh",
    "/features/organic-traffic-monitor",
    "/pricing",
    "/guides/migration-checklist",
]


def ensure_demo_connection(db: Session) -> PropertyConnection:
    user = db.scalar(select(User).where(User.email == "demo@example.com"))
    if not user:
        try:
            user = User(email="demo@example.com", google_subject="demo-user", full_name="Demo User")
            db.add(user)
            db.flush()
        except IntegrityError:
            db.rollback()
            user = db.scalar(select(User).where(User.google_subject == "demo-user"))

    google_connection = db.scalar(select(GoogleConnection).where(GoogleConnection.user_id == user.id))
    if not google_connection:
        try:
            google_connection = GoogleConnection(
                user_id=user.id,
                google_account_email=user.email,
                access_token=None,
                refresh_token_encrypted=encrypt_text("demo-refresh-token"),
                token_uri="https://oauth2.googleapis.com/token",
                scopes="demo",
            )
            db.add(google_connection)
            db.flush()
        except IntegrityError:
            db.rollback()
            google_connection = db.scalar(select(GoogleConnection).where(GoogleConnection.user_id == user.id))

    property_connection = db.scalar(select(PropertyConnection).where(PropertyConnection.user_id == user.id))
    if not property_connection:
        try:
            property_connection = PropertyConnection(
                user_id=user.id,
                google_connection_id=google_connection.id,
                name="Demo Property Pair",
                gsc_property_id="sc-domain:demo.example.com",
                gsc_property_label="demo.example.com",
                ga4_property_id="123456789",
                ga4_property_label="Demo GA4 Property",
            )
            db.add(property_connection)
            db.commit()
            db.refresh(property_connection)
        except IntegrityError:
            db.rollback()
            property_connection = db.scalar(select(PropertyConnection).where(PropertyConnection.user_id == user.id))

    if not db.scalar(select(PageDailyMetric).where(PageDailyMetric.property_connection_id == property_connection.id).limit(1)):
        seed_demo_metrics(db, property_connection.id)
    return property_connection


def seed_demo_metrics(db: Session, property_connection_id: int) -> None:
    today = date.today()
    start_date = today - timedelta(days=729)
    rows: list[PageDailyMetric] = []
    for offset in range(730):
        metric_date = start_date + timedelta(days=offset)
        for page_index, page_key in enumerate(DEMO_PAGES):
            seasonality = 1 + ((metric_date.timetuple().tm_yday % 30) / 200)
            current_year_penalty = 0.72 if metric_date >= today - timedelta(days=364) and page_index < 3 else 1.0
            recent_penalty = 0.65 if metric_date >= today - timedelta(days=89) and page_index in {0, 2} else 1.0
            base_sessions = int((150 - page_index * 18) * seasonality * current_year_penalty * recent_penalty)
            base_clicks = int((90 - page_index * 10) * seasonality * current_year_penalty * recent_penalty)
            impressions = int((1200 - page_index * 120) * seasonality * (0.88 if current_year_penalty < 1 else 1.0))
            position = Decimal("4.2") + Decimal(str(page_index * 0.4)) + (Decimal("0.8") if current_year_penalty < 1 else Decimal("0"))
            rows.append(
                PageDailyMetric(
                    property_connection_id=property_connection_id,
                    metric_date=metric_date,
                    page_key=page_key,
                    source_page_url=f"https://demo.example.com{page_key}",
                    ga4_sessions=base_sessions,
                    ga4_page_views=int(base_sessions * 1.7),
                    ga4_engaged_sessions=int(base_sessions * 0.7),
                    gsc_clicks=base_clicks,
                    gsc_impressions=impressions,
                    gsc_ctr=Decimal(str(round(base_clicks / max(impressions, 1), 4))),
                    gsc_position=position,
                )
            )
    db.add_all(rows)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
