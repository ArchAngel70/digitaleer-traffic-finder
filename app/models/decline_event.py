from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, DateTime, ForeignKey, Index, Numeric, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


class DeclineEvent(Base):
    __tablename__ = "decline_events"
    __table_args__ = (
        UniqueConstraint("property_connection_id", "page_key", name="uq_decline_event_connection_page"),
        Index("ix_decline_event_property_severity", "property_connection_id", "severity_score"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    property_connection_id: Mapped[int] = mapped_column(ForeignKey("property_connections.id", ondelete="CASCADE"), index=True)
    page_key: Mapped[str] = mapped_column(String(2048), index=True)
    first_detected_at: Mapped[date] = mapped_column(Date, index=True)
    last_evaluated_at: Mapped[date] = mapped_column(Date, index=True)
    decline_type: Mapped[str] = mapped_column(String(64), index=True)
    diagnosis_label: Mapped[str] = mapped_column(String(128), index=True)
    severity_score: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=0)
    annual_sessions_current: Mapped[int] = mapped_column(default=0)
    annual_sessions_baseline: Mapped[int] = mapped_column(default=0)
    annual_session_change_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    ninety_day_sessions_current: Mapped[int] = mapped_column(default=0)
    ninety_day_sessions_baseline: Mapped[int] = mapped_column(default=0)
    ninety_day_session_change_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    annual_clicks_current: Mapped[int] = mapped_column(default=0)
    annual_clicks_baseline: Mapped[int] = mapped_column(default=0)
    annual_click_change_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    ninety_day_clicks_current: Mapped[int] = mapped_column(default=0)
    ninety_day_clicks_baseline: Mapped[int] = mapped_column(default=0)
    ninety_day_click_change_pct: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    annual_impressions_current: Mapped[int] = mapped_column(default=0)
    annual_impressions_baseline: Mapped[int] = mapped_column(default=0)
    ninety_day_impressions_current: Mapped[int] = mapped_column(default=0)
    ninety_day_impressions_baseline: Mapped[int] = mapped_column(default=0)
    avg_position_current: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    avg_position_baseline: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    avg_position_delta: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    property_connection = relationship("PropertyConnection", back_populates="decline_events")
