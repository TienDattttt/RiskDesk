"""Track watchlist views and retain soft-deleted lists."""

import sqlalchemy as sa
from alembic import op

from app.db.base import BOOLEAN, TIMESTAMP, json_check


revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("watchlists", sa.Column("is_active", BOOLEAN, nullable=False, server_default=sa.true()))
    op.create_table(
        "watchlist_views",
        sa.Column("watchlist_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("last_viewed_at", TIMESTAMP, nullable=False),
        sa.Column("score_snapshot", sa.NVARCHAR(), nullable=False),
        json_check("score_snapshot"),
        sa.ForeignKeyConstraint(["watchlist_id"], ["watchlists.id"], name=op.f("fk_watchlist_views_watchlist_id_watchlists")),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_watchlist_views_user_id_users")),
        sa.PrimaryKeyConstraint("watchlist_id", "user_id", name=op.f("pk_watchlist_views")),
    )


def downgrade() -> None:
    op.drop_table("watchlist_views")
    op.drop_column("watchlists", "is_active", mssql_drop_default=True)
