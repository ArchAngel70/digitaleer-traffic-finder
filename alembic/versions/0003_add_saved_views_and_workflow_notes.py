"""add saved views and workflow notes"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = "0003_add_saved_views_and_workflow_notes"
down_revision = "0002_add_page_query_daily_metrics"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)

    if not inspector.has_table("saved_views"):
        op.create_table(
            "saved_views",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("property_connection_id", sa.Integer(), sa.ForeignKey("property_connections.id", ondelete="CASCADE"), nullable=False),
            sa.Column("report_type", sa.String(length=64), nullable=False),
            sa.Column("name", sa.String(length=255), nullable=False),
            sa.Column("lens", sa.String(length=32), nullable=True),
            sa.Column("include_terms", sa.Text(), nullable=True),
            sa.Column("exclude_terms", sa.Text(), nullable=True),
            sa.Column("limit_value", sa.String(length=16), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
            sa.UniqueConstraint(
                "user_id",
                "property_connection_id",
                "report_type",
                "name",
                name="uq_saved_view_user_property_report_name",
            ),
        )
        inspector = inspect(bind)

    saved_view_indexes = {index["name"] for index in inspector.get_indexes("saved_views")}
    if "ix_saved_views_user_id" not in saved_view_indexes:
        op.create_index("ix_saved_views_user_id", "saved_views", ["user_id"], unique=False)
    if "ix_saved_views_property_connection_id" not in saved_view_indexes:
        op.create_index("ix_saved_views_property_connection_id", "saved_views", ["property_connection_id"], unique=False)
    if "ix_saved_views_report_type" not in saved_view_indexes:
        op.create_index("ix_saved_views_report_type", "saved_views", ["report_type"], unique=False)

    if not inspector.has_table("workflow_notes"):
        op.create_table(
            "workflow_notes",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("property_connection_id", sa.Integer(), sa.ForeignKey("property_connections.id", ondelete="CASCADE"), nullable=False),
            sa.Column("subject_type", sa.String(length=64), nullable=False),
            sa.Column("subject_key", sa.String(length=2048), nullable=False),
            sa.Column("decision_status", sa.String(length=64), nullable=True),
            sa.Column("note_text", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
            sa.UniqueConstraint(
                "user_id",
                "property_connection_id",
                "subject_type",
                "subject_key",
                name="uq_workflow_note_user_property_subject",
            ),
        )
        inspector = inspect(bind)

    workflow_note_indexes = {index["name"] for index in inspector.get_indexes("workflow_notes")}
    if "ix_workflow_notes_user_id" not in workflow_note_indexes:
        op.create_index("ix_workflow_notes_user_id", "workflow_notes", ["user_id"], unique=False)
    if "ix_workflow_notes_property_connection_id" not in workflow_note_indexes:
        op.create_index("ix_workflow_notes_property_connection_id", "workflow_notes", ["property_connection_id"], unique=False)
    if "ix_workflow_notes_subject_type" not in workflow_note_indexes:
        op.create_index("ix_workflow_notes_subject_type", "workflow_notes", ["subject_type"], unique=False)
    if "ix_workflow_notes_subject_key" not in workflow_note_indexes:
        op.create_index("ix_workflow_notes_subject_key", "workflow_notes", ["subject_key"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_workflow_notes_subject_key", table_name="workflow_notes")
    op.drop_index("ix_workflow_notes_subject_type", table_name="workflow_notes")
    op.drop_index("ix_workflow_notes_property_connection_id", table_name="workflow_notes")
    op.drop_index("ix_workflow_notes_user_id", table_name="workflow_notes")
    op.drop_table("workflow_notes")

    op.drop_index("ix_saved_views_report_type", table_name="saved_views")
    op.drop_index("ix_saved_views_property_connection_id", table_name="saved_views")
    op.drop_index("ix_saved_views_user_id", table_name="saved_views")
    op.drop_table("saved_views")
