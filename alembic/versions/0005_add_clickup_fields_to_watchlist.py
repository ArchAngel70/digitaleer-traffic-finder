"""add clickup fields to watchlist

Revision ID: 0005_add_clickup_fields_to_watchlist
Revises: 0004_add_watchlist_items
Create Date: 2026-04-25
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0005_add_clickup_fields_to_watchlist"
down_revision = "0004_add_watchlist_items"
branch_labels = None
depends_on = None


def _table_exists(table_name: str) -> bool:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    return table_name in inspector.get_table_names()


def _column_names(table_name: str) -> set[str]:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    return {column["name"] for column in inspector.get_columns(table_name)}


def _index_names(table_name: str) -> set[str]:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    return {index["name"] for index in inspector.get_indexes(table_name)}


def upgrade() -> None:
    if not _table_exists("watchlist_items"):
        return

    columns = _column_names("watchlist_items")
    if "clickup_task_id" not in columns:
        op.add_column("watchlist_items", sa.Column("clickup_task_id", sa.String(length=128), nullable=True))
    if "clickup_sync_status" not in columns:
        op.add_column("watchlist_items", sa.Column("clickup_sync_status", sa.String(length=64), nullable=True))
    if "clickup_last_synced_at" not in columns:
        op.add_column("watchlist_items", sa.Column("clickup_last_synced_at", sa.DateTime(timezone=True), nullable=True))
    if "clickup_last_error" not in columns:
        op.add_column("watchlist_items", sa.Column("clickup_last_error", sa.Text(), nullable=True))

    indexes = _index_names("watchlist_items")
    if "ix_watchlist_items_clickup_task_id" not in indexes:
        op.create_index("ix_watchlist_items_clickup_task_id", "watchlist_items", ["clickup_task_id"])


def downgrade() -> None:
    if not _table_exists("watchlist_items"):
        return

    indexes = _index_names("watchlist_items")
    if "ix_watchlist_items_clickup_task_id" in indexes:
        op.drop_index("ix_watchlist_items_clickup_task_id", table_name="watchlist_items")

    columns = _column_names("watchlist_items")
    if "clickup_last_error" in columns:
        op.drop_column("watchlist_items", "clickup_last_error")
    if "clickup_last_synced_at" in columns:
        op.drop_column("watchlist_items", "clickup_last_synced_at")
    if "clickup_sync_status" in columns:
        op.drop_column("watchlist_items", "clickup_sync_status")
    if "clickup_task_id" in columns:
        op.drop_column("watchlist_items", "clickup_task_id")
