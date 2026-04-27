"""add workflow annotations and brand terms

Revision ID: 0009_add_workflow_annotations_and_brand_terms
Revises: 0008_add_clickup_assignee_and_due_date_to_watchlist
Create Date: 2026-04-26
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0009_add_workflow_annotations_and_brand_terms"
down_revision = "0008_add_clickup_assignee_and_due_date_to_watchlist"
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
    if _table_exists("workflow_notes"):
        workflow_columns = _column_names("workflow_notes")
        if "task_stage" not in workflow_columns:
            op.add_column("workflow_notes", sa.Column("task_stage", sa.String(length=64), nullable=True))

    if _table_exists("property_connections"):
        property_columns = _column_names("property_connections")
        if "brand_terms" not in property_columns:
            op.add_column("property_connections", sa.Column("brand_terms", sa.String(length=512), nullable=True))

    if not _table_exists("change_annotations"):
        op.create_table(
            "change_annotations",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("property_connection_id", sa.Integer(), sa.ForeignKey("property_connections.id", ondelete="CASCADE"), nullable=False),
            sa.Column("subject_type", sa.String(length=64), nullable=False),
            sa.Column("subject_key", sa.String(length=2048), nullable=False),
            sa.Column("change_type", sa.String(length=128), nullable=False),
            sa.Column("details", sa.Text(), nullable=True),
            sa.Column("effective_date", sa.Date(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
            sa.UniqueConstraint(
                "user_id",
                "property_connection_id",
                "subject_type",
                "subject_key",
                "effective_date",
                "change_type",
                name="uq_change_annotation_user_property_subject_date_type",
            ),
        )

    annotation_indexes = _index_names("change_annotations") if _table_exists("change_annotations") else set()
    if "ix_change_annotations_user_id" not in annotation_indexes:
        op.create_index("ix_change_annotations_user_id", "change_annotations", ["user_id"])
    if "ix_change_annotations_property_connection_id" not in annotation_indexes:
        op.create_index("ix_change_annotations_property_connection_id", "change_annotations", ["property_connection_id"])
    if "ix_change_annotations_subject_type" not in annotation_indexes:
        op.create_index("ix_change_annotations_subject_type", "change_annotations", ["subject_type"])
    if "ix_change_annotations_subject_key" not in annotation_indexes:
        op.create_index("ix_change_annotations_subject_key", "change_annotations", ["subject_key"])
    if "ix_change_annotations_change_type" not in annotation_indexes:
        op.create_index("ix_change_annotations_change_type", "change_annotations", ["change_type"])
    if "ix_change_annotations_effective_date" not in annotation_indexes:
        op.create_index("ix_change_annotations_effective_date", "change_annotations", ["effective_date"])


def downgrade() -> None:
    if _table_exists("change_annotations"):
        for index_name in [
            "ix_change_annotations_effective_date",
            "ix_change_annotations_change_type",
            "ix_change_annotations_subject_key",
            "ix_change_annotations_subject_type",
            "ix_change_annotations_property_connection_id",
            "ix_change_annotations_user_id",
        ]:
            if index_name in _index_names("change_annotations"):
                op.drop_index(index_name, table_name="change_annotations")
        op.drop_table("change_annotations")

    if _table_exists("property_connections") and "brand_terms" in _column_names("property_connections"):
        op.drop_column("property_connections", "brand_terms")

    if _table_exists("workflow_notes") and "task_stage" in _column_names("workflow_notes"):
        op.drop_column("workflow_notes", "task_stage")
