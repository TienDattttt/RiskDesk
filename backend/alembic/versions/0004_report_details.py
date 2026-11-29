"""Store report source and model provenance."""

import sqlalchemy as sa
from alembic import op

from app.db.base import json_check


revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("reports", "model_version", existing_type=sa.NVARCHAR(50), type_=sa.NVARCHAR(),
                    existing_nullable=False)
    op.add_column("reports", sa.Column("details", sa.NVARCHAR()))
    constraint = json_check("details", nullable=True)
    op.create_check_constraint(op.f("ck_reports_details"), "reports", constraint.sqltext)


def downgrade() -> None:
    op.alter_column("reports", "model_version", existing_type=sa.NVARCHAR(), type_=sa.NVARCHAR(50),
                    existing_nullable=False)
    op.drop_constraint(op.f("ck_reports_details"), "reports", type_="check")
    op.drop_column("reports", "details")
