from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


class SavedView(Base):
    __tablename__ = "saved_views"
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "property_connection_id",
            "report_type",
            "name",
            name="uq_saved_view_user_property_report_name",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    property_connection_id: Mapped[int] = mapped_column(ForeignKey("property_connections.id", ondelete="CASCADE"), index=True)
    report_type: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(255))
    lens: Mapped[str | None] = mapped_column(String(32), nullable=True)
    include_terms: Mapped[str | None] = mapped_column(Text, nullable=True)
    exclude_terms: Mapped[str | None] = mapped_column(Text, nullable=True)
    limit_value: Mapped[str | None] = mapped_column(String(16), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    user = relationship("User", back_populates="saved_views")
    property_connection = relationship("PropertyConnection", back_populates="saved_views")
