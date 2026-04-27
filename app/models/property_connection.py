from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


class PropertyConnection(Base):
    __tablename__ = "property_connections"
    __table_args__ = (
        UniqueConstraint("user_id", "google_connection_id", "gsc_property_id", "ga4_property_id", name="uq_property_connection_user_pair"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    google_connection_id: Mapped[int] = mapped_column(ForeignKey("google_connections.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(255), default="Primary Property Pair")
    gsc_property_id: Mapped[str] = mapped_column(String(512), index=True)
    gsc_property_label: Mapped[str] = mapped_column(String(512))
    ga4_property_id: Mapped[str] = mapped_column(String(64), index=True)
    ga4_property_label: Mapped[str] = mapped_column(String(255))
    brand_terms: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    user = relationship("User", back_populates="property_connections")
    google_connection = relationship("GoogleConnection", back_populates="property_connections")
    daily_metrics = relationship("PageDailyMetric", back_populates="property_connection", cascade="all, delete-orphan")
    query_metrics = relationship("PageQueryDailyMetric", back_populates="property_connection", cascade="all, delete-orphan")
    decline_events = relationship("DeclineEvent", back_populates="property_connection", cascade="all, delete-orphan")
    sync_runs = relationship("SyncRun", back_populates="property_connection", cascade="all, delete-orphan")
    saved_views = relationship("SavedView", back_populates="property_connection", cascade="all, delete-orphan")
    watchlist_items = relationship("WatchlistItem", back_populates="property_connection", cascade="all, delete-orphan")
    workflow_notes = relationship("WorkflowNote", back_populates="property_connection", cascade="all, delete-orphan")
    change_annotations = relationship("ChangeAnnotation", back_populates="property_connection", cascade="all, delete-orphan")
