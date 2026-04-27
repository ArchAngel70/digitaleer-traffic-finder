"""add page query daily metrics"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = "0002_add_page_query_daily_metrics"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)

    if not inspector.has_table("page_query_daily_metrics"):
        op.create_table(
            "page_query_daily_metrics",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("property_connection_id", sa.Integer(), sa.ForeignKey("property_connections.id", ondelete="CASCADE"), nullable=False),
            sa.Column("metric_date", sa.Date(), nullable=False),
            sa.Column("page_key", sa.String(length=2048), nullable=False),
            sa.Column("query", sa.String(length=1024), nullable=False),
            sa.Column("gsc_clicks", sa.Integer(), nullable=False),
            sa.Column("gsc_impressions", sa.Integer(), nullable=False),
            sa.Column("gsc_ctr", sa.Numeric(10, 4), nullable=True),
            sa.Column("gsc_position", sa.Numeric(10, 4), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
            sa.UniqueConstraint(
                "property_connection_id",
                "metric_date",
                "page_key",
                "query",
                name="uq_page_query_daily_metric_connection_date_page_query",
            ),
        )
        inspector = inspect(bind)

    existing_indexes = {index["name"] for index in inspector.get_indexes("page_query_daily_metrics")}
    if "ix_page_query_daily_metrics_property_connection_id" not in existing_indexes:
        op.create_index("ix_page_query_daily_metrics_property_connection_id", "page_query_daily_metrics", ["property_connection_id"], unique=False)
    if "ix_page_query_daily_metrics_metric_date" not in existing_indexes:
        op.create_index("ix_page_query_daily_metrics_metric_date", "page_query_daily_metrics", ["metric_date"], unique=False)
    if "ix_page_query_daily_metrics_page_key" not in existing_indexes:
        op.create_index("ix_page_query_daily_metrics_page_key", "page_query_daily_metrics", ["page_key"], unique=False)
    if "ix_page_query_daily_metrics_query" not in existing_indexes:
        op.create_index("ix_page_query_daily_metrics_query", "page_query_daily_metrics", ["query"], unique=False)
    if "ix_page_query_daily_metric_property_page_query_date" not in existing_indexes:
        op.create_index(
            "ix_page_query_daily_metric_property_page_query_date",
            "page_query_daily_metrics",
            ["property_connection_id", "page_key", "query", "metric_date"],
            unique=False,
        )


def downgrade() -> None:
    op.drop_index("ix_page_query_daily_metric_property_page_query_date", table_name="page_query_daily_metrics")
    op.drop_index("ix_page_query_daily_metrics_query", table_name="page_query_daily_metrics")
    op.drop_index("ix_page_query_daily_metrics_page_key", table_name="page_query_daily_metrics")
    op.drop_index("ix_page_query_daily_metrics_metric_date", table_name="page_query_daily_metrics")
    op.drop_index("ix_page_query_daily_metrics_property_connection_id", table_name="page_query_daily_metrics")
    op.drop_table("page_query_daily_metrics")
