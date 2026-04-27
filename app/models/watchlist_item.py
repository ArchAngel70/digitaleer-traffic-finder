from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, String, Text, UniqueConstraint, func, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


class WatchlistItem(Base):
    __tablename__ = "watchlist_items"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "property_connection_id",
            "subject_type",
            "subject_key",
            name="uq_watchlist_item_user_property_subject",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    property_connection_id: Mapped[int] = mapped_column(ForeignKey("property_connections.id", ondelete="CASCADE"), index=True)
    subject_type: Mapped[str] = mapped_column(String(64), index=True)
    subject_key: Mapped[str] = mapped_column(String(2048), index=True)
    title: Mapped[str] = mapped_column(String(512))
    detail_url: Mapped[str] = mapped_column(String(2048))
    send_to_clickup: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    clickup_list_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    clickup_assignee_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    clickup_due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    clickup_task_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    clickup_sync_status: Mapped[str | None] = mapped_column(String(64), nullable=True)
    clickup_last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    clickup_last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    user = relationship("User", back_populates="watchlist_items")
    property_connection = relationship("PropertyConnection", back_populates="watchlist_items")
