"""Add alert rule scope, assignment and batch deduplication."""

import sqlalchemy as sa
from alembic import op

from app.db.base import TIMESTAMP


revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("alert_rules", sa.Column("watchlist_id", sa.Integer()))
    op.add_column("alert_rules", sa.Column("deleted_at", TIMESTAMP))
    op.create_foreign_key(
        op.f("fk_alert_rules_watchlist_id_watchlists"), "alert_rules", "watchlists", ["watchlist_id"], ["id"],
    )
    op.add_column("alerts", sa.Column("assigned_to", sa.Integer()))
    op.add_column("alerts", sa.Column("batch_id", sa.NVARCHAR(36)))
    op.create_foreign_key(op.f("fk_alerts_assigned_to_users"), "alerts", "users", ["assigned_to"], ["id"])
    op.create_index(
        "ux_alerts_batch_rule_company", "alerts", ["batch_id", "rule_id", "company_id"],
        unique=True, mssql_where=sa.text("batch_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("ux_alerts_batch_rule_company", table_name="alerts")
    op.drop_constraint(op.f("fk_alerts_assigned_to_users"), "alerts", type_="foreignkey")
    op.drop_column("alerts", "batch_id")
    op.drop_column("alerts", "assigned_to")
    op.drop_constraint(op.f("fk_alert_rules_watchlist_id_watchlists"), "alert_rules", type_="foreignkey")
    op.drop_column("alert_rules", "deleted_at")
    op.drop_column("alert_rules", "watchlist_id")
