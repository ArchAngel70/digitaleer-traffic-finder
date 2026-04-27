"""add watchlist items

Revision ID: 0004_add_watchlist_items
Revises: 0003_add_saved_views_and_workflow_notes
Create Date: 2026-04-25
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0004_add_watchlist_items"
down_revision = "0003_add_saved_views_and_workflow_notes"
branch_labels = None
depends_on = None


def _table_exists(table_name: str) -> bool:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    return table_name in inspector.get_table_names()


def upgrade() -> None:
    if _table_exists("watchlist_items"):
        return

    op.create_table(
        "watchlist_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("property_connection_id", sa.Integer(), sa.ForeignKey("property_connections.id", ondelete="CASCADE"), nullable=False),
        sa.Column("subject_type", sa.String(length=64), nullable=False),
        sa.Column("subject_key", sa.String(length=2048), nullable=False),
        sa.Column("title", sa.String(length=512), nullable=False),
        sa.Column("detail_url", sa.String(length=2048), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.UniqueConstraint(
            "user_id",
            "property_connection_id",
            "subject_type",
            "subject_key",
            name="uq_watchlist_item_user_property_subject",
        ),
    )
    op.create_index("ix_watchlist_items_user_id", "watchlist_items", ["user_id"])
    op.create_index("ix_watchlist_items_property_connection_id", "watchlist_items", ["property_connection_id"])
    op.create_index("ix_watchlist_items_subject_type", "watchlist_items", ["subject_type"])
    op.create_index("ix_watchlist_items_subject_key", "watchlist_items", ["subject_key"])


def downgrade() -> None:
    if not _table_exists("watchlist_items"):
        return

    op.drop_index("ix_watchlist_items_subject_key", table_name="watchlist_items")
    op.drop_index("ix_watchlist_items_subject_type", table_name="watchlist_items")
    op.drop_index("ix_watchlist_items_property_connection_id", table_name="watchlist_items")
    op.drop_index("ix_watchlist_items_user_id", table_name="watchlist_items")
    op.drop_table("watchlist_items")
