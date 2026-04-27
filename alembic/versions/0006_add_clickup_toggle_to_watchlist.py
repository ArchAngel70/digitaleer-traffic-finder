"""add clickup toggle to watchlist

Revision ID: 0006_add_clickup_toggle_to_watchlist
Revises: 0005_add_clickup_fields_to_watchlist
Create Date: 2026-04-26
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0006_add_clickup_toggle_to_watchlist"
down_revision = "0005_add_clickup_fields_to_watchlist"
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


def upgrade() -> None:
    if not _table_exists("watchlist_items"):
        return

    columns = _column_names("watchlist_items")
    if "send_to_clickup" not in columns:
        op.add_column(
            "watchlist_items",
            sa.Column("send_to_clickup", sa.Boolean(), nullable=False, server_default=sa.true()),
        )


def downgrade() -> None:
    if not _table_exists("watchlist_items"):
        return

    columns = _column_names("watchlist_items")
    if "send_to_clickup" in columns:
        op.drop_column("watchlist_items", "send_to_clickup")
