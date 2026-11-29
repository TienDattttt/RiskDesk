"""Backfill Vietnamese issuer names for the bundled financial universe."""

import sqlalchemy as sa
from alembic import op

from app.db.company_names import load_company_names


revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    companies = sa.table(
        "companies", sa.column("ticker", sa.NVARCHAR(20)), sa.column("name", sa.NVARCHAR(500)),
        sa.column("updated_at", sa.DateTime()),
    )
    names = sa.values(
        sa.column("ticker", sa.NVARCHAR(20)), sa.column("name", sa.NVARCHAR(500)), name="company_names",
    ).data(list(load_company_names().items()))
    op.execute(
        companies.update()
        .where(companies.c.ticker == names.c.ticker, sa.func.upper(sa.func.trim(companies.c.name)) == names.c.ticker)
        .values(name=names.c.name, updated_at=sa.func.sysutcdatetime())
    )


def downgrade() -> None:
    # Keep verified names when rolling back the application.
    pass
