from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, DateTime, ForeignKey, Index, Numeric, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


class PageQueryDailyMetric(Base):
    __tablename__ = "page_query_daily_metrics"
    __table_args__ = (
        UniqueConstraint(
            "property_connection_id",
            "metric_date",
            "page_key",
            "query",
            name="uq_page_query_daily_metric_connection_date_page_query",
        ),
        Index(
            "ix_page_query_daily_metric_property_page_query_date",
            "property_connection_id",
            "page_key",
            "query",
            "metric_date",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    property_connection_id: Mapped[int] = mapped_column(ForeignKey("property_connections.id", ondelete="CASCADE"), index=True)
    metric_date: Mapped[date] = mapped_column(Date, index=True)
    page_key: Mapped[str] = mapped_column(String(2048), index=True)
    query: Mapped[str] = mapped_column(String(1024), index=True)
    gsc_clicks: Mapped[int] = mapped_column(default=0)
    gsc_impressions: Mapped[int] = mapped_column(default=0)
    gsc_ctr: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    gsc_position: Mapped[Decimal | None] = mapped_column(Numeric(10, 4), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    property_connection = relationship("PropertyConnection", back_populates="query_metrics")
