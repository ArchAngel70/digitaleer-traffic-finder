"""initial schema"""

from alembic import op
import sqlalchemy as sa


revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("google_subject", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)
    op.create_index("ix_users_google_subject", "users", ["google_subject"], unique=True)

    op.create_table(
        "google_connections",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("google_account_email", sa.String(length=255), nullable=False),
        sa.Column("access_token", sa.Text(), nullable=True),
        sa.Column("refresh_token_encrypted", sa.Text(), nullable=False),
        sa.Column("token_uri", sa.String(length=500), nullable=True),
        sa.Column("scopes", sa.Text(), nullable=True),
        sa.Column("token_expiry", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.UniqueConstraint("user_id", "google_account_email", name="uq_google_connection_user_email"),
    )
    op.create_index("ix_google_connections_user_id", "google_connections", ["user_id"], unique=False)
    op.create_index("ix_google_connections_google_account_email", "google_connections", ["google_account_email"], unique=False)

    op.create_table(
        "property_connections",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("google_connection_id", sa.Integer(), sa.ForeignKey("google_connections.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("gsc_property_id", sa.String(length=512), nullable=False),
        sa.Column("gsc_property_label", sa.String(length=512), nullable=False),
        sa.Column("ga4_property_id", sa.String(length=64), nullable=False),
        sa.Column("ga4_property_label", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.UniqueConstraint("user_id", "google_connection_id", "gsc_property_id", "ga4_property_id", name="uq_property_connection_user_pair"),
    )
    op.create_index("ix_property_connections_user_id", "property_connections", ["user_id"], unique=False)
    op.create_index("ix_property_connections_gsc_property_id", "property_connections", ["gsc_property_id"], unique=False)
    op.create_index("ix_property_connections_ga4_property_id", "property_connections", ["ga4_property_id"], unique=False)

    op.create_table(
        "page_daily_metrics",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("property_connection_id", sa.Integer(), sa.ForeignKey("property_connections.id", ondelete="CASCADE"), nullable=False),
        sa.Column("metric_date", sa.Date(), nullable=False),
        sa.Column("page_key", sa.String(length=2048), nullable=False),
        sa.Column("source_page_url", sa.String(length=2048), nullable=True),
        sa.Column("ga4_sessions", sa.Integer(), nullable=False),
        sa.Column("ga4_page_views", sa.Integer(), nullable=False),
        sa.Column("ga4_engaged_sessions", sa.Integer(), nullable=False),
        sa.Column("gsc_clicks", sa.Integer(), nullable=False),
        sa.Column("gsc_impressions", sa.Integer(), nullable=False),
        sa.Column("gsc_ctr", sa.Numeric(10, 4), nullable=True),
        sa.Column("gsc_position", sa.Numeric(10, 4), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.UniqueConstraint("property_connection_id", "metric_date", "page_key", name="uq_page_daily_metric_connection_date_page"),
    )
    op.create_index("ix_page_daily_metrics_property_connection_id", "page_daily_metrics", ["property_connection_id"], unique=False)
    op.create_index("ix_page_daily_metrics_metric_date", "page_daily_metrics", ["metric_date"], unique=False)
    op.create_index("ix_page_daily_metrics_page_key", "page_daily_metrics", ["page_key"], unique=False)
    op.create_index("ix_page_daily_metric_property_page_date", "page_daily_metrics", ["property_connection_id", "page_key", "metric_date"], unique=False)

    op.create_table(
        "decline_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("property_connection_id", sa.Integer(), sa.ForeignKey("property_connections.id", ondelete="CASCADE"), nullable=False),
        sa.Column("page_key", sa.String(length=2048), nullable=False),
        sa.Column("first_detected_at", sa.Date(), nullable=False),
        sa.Column("last_evaluated_at", sa.Date(), nullable=False),
        sa.Column("decline_type", sa.String(length=64), nullable=False),
        sa.Column("diagnosis_label", sa.String(length=128), nullable=False),
        sa.Column("severity_score", sa.Numeric(10, 2), nullable=False),
        sa.Column("annual_sessions_current", sa.Integer(), nullable=False),
        sa.Column("annual_sessions_baseline", sa.Integer(), nullable=False),
        sa.Column("annual_session_change_pct", sa.Numeric(10, 4), nullable=True),
        sa.Column("ninety_day_sessions_current", sa.Integer(), nullable=False),
        sa.Column("ninety_day_sessions_baseline", sa.Integer(), nullable=False),
        sa.Column("ninety_day_session_change_pct", sa.Numeric(10, 4), nullable=True),
        sa.Column("annual_clicks_current", sa.Integer(), nullable=False),
        sa.Column("annual_clicks_baseline", sa.Integer(), nullable=False),
        sa.Column("annual_click_change_pct", sa.Numeric(10, 4), nullable=True),
        sa.Column("ninety_day_clicks_current", sa.Integer(), nullable=False),
        sa.Column("ninety_day_clicks_baseline", sa.Integer(), nullable=False),
        sa.Column("ninety_day_click_change_pct", sa.Numeric(10, 4), nullable=True),
        sa.Column("annual_impressions_current", sa.Integer(), nullable=False),
        sa.Column("annual_impressions_baseline", sa.Integer(), nullable=False),
        sa.Column("ninety_day_impressions_current", sa.Integer(), nullable=False),
        sa.Column("ninety_day_impressions_baseline", sa.Integer(), nullable=False),
        sa.Column("avg_position_current", sa.Numeric(10, 4), nullable=True),
        sa.Column("avg_position_baseline", sa.Numeric(10, 4), nullable=True),
        sa.Column("avg_position_delta", sa.Numeric(10, 4), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
        sa.UniqueConstraint("property_connection_id", "page_key", name="uq_decline_event_connection_page"),
    )
    op.create_index("ix_decline_events_property_connection_id", "decline_events", ["property_connection_id"], unique=False)
    op.create_index("ix_decline_events_page_key", "decline_events", ["page_key"], unique=False)
    op.create_index("ix_decline_events_first_detected_at", "decline_events", ["first_detected_at"], unique=False)
    op.create_index("ix_decline_events_last_evaluated_at", "decline_events", ["last_evaluated_at"], unique=False)
    op.create_index("ix_decline_events_decline_type", "decline_events", ["decline_type"], unique=False)
    op.create_index("ix_decline_events_diagnosis_label", "decline_events", ["diagnosis_label"], unique=False)
    op.create_index("ix_decline_event_property_severity", "decline_events", ["property_connection_id", "severity_score"], unique=False)

    op.create_table(
        "sync_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("property_connection_id", sa.Integer(), sa.ForeignKey("property_connections.id", ondelete="CASCADE"), nullable=False),
        sa.Column("run_type", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("records_processed", sa.Integer(), nullable=False),
        sa.Column("message", sa.String(length=255), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
    )
    op.create_index("ix_sync_runs_property_connection_id", "sync_runs", ["property_connection_id"], unique=False)
    op.create_index("ix_sync_runs_run_type", "sync_runs", ["run_type"], unique=False)
    op.create_index("ix_sync_runs_status", "sync_runs", ["status"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_sync_runs_status", table_name="sync_runs")
    op.drop_index("ix_sync_runs_run_type", table_name="sync_runs")
    op.drop_index("ix_sync_runs_property_connection_id", table_name="sync_runs")
    op.drop_table("sync_runs")
    op.drop_index("ix_decline_event_property_severity", table_name="decline_events")
    op.drop_index("ix_decline_events_diagnosis_label", table_name="decline_events")
    op.drop_index("ix_decline_events_decline_type", table_name="decline_events")
    op.drop_index("ix_decline_events_last_evaluated_at", table_name="decline_events")
    op.drop_index("ix_decline_events_first_detected_at", table_name="decline_events")
    op.drop_index("ix_decline_events_page_key", table_name="decline_events")
    op.drop_index("ix_decline_events_property_connection_id", table_name="decline_events")
    op.drop_table("decline_events")
    op.drop_index("ix_page_daily_metric_property_page_date", table_name="page_daily_metrics")
    op.drop_index("ix_page_daily_metrics_page_key", table_name="page_daily_metrics")
    op.drop_index("ix_page_daily_metrics_metric_date", table_name="page_daily_metrics")
    op.drop_index("ix_page_daily_metrics_property_connection_id", table_name="page_daily_metrics")
    op.drop_table("page_daily_metrics")
    op.drop_index("ix_property_connections_ga4_property_id", table_name="property_connections")
    op.drop_index("ix_property_connections_gsc_property_id", table_name="property_connections")
    op.drop_index("ix_property_connections_user_id", table_name="property_connections")
    op.drop_table("property_connections")
    op.drop_index("ix_google_connections_google_account_email", table_name="google_connections")
    op.drop_index("ix_google_connections_user_id", table_name="google_connections")
    op.drop_table("google_connections")
    op.drop_index("ix_users_google_subject", table_name="users")
    op.drop_index("ix_users_email", table_name="users")
    op.drop_table("users")
