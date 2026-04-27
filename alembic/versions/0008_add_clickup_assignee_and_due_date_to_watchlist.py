"""add clickup assignee and due date to watchlist

Revision ID: 0008_add_clickup_assignee_and_due_date_to_watchlist
Revises: 0007_add_clickup_list_id_to_watchlist
Create Date: 2026-04-26
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0008_add_clickup_assignee_and_due_date_to_watchlist"
down_revision = "0007_add_clickup_list_id_to_watchlist"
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
    if "clickup_assignee_id" not in columns:
        op.add_column("watchlist_items", sa.Column("clickup_assignee_id", sa.String(length=128), nullable=True))
    if "clickup_due_date" not in columns:
        op.add_column("watchlist_items", sa.Column("clickup_due_date", sa.Date(), nullable=True))

    indexes = _index_names("watchlist_items")
    if "ix_watchlist_items_clickup_assignee_id" not in indexes:
        op.create_index("ix_watchlist_items_clickup_assignee_id", "watchlist_items", ["clickup_assignee_id"])


def downgrade() -> None:
    if not _table_exists("watchlist_items"):
        return

    indexes = _index_names("watchlist_items")
    if "ix_watchlist_items_clickup_assignee_id" in indexes:
        op.drop_index("ix_watchlist_items_clickup_assignee_id", table_name="watchlist_items")

    columns = _column_names("watchlist_items")
    if "clickup_due_date" in columns:
        op.drop_column("watchlist_items", "clickup_due_date")
    if "clickup_assignee_id" in columns:
        op.drop_column("watchlist_items", "clickup_assignee_id")
