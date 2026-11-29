"""Track account token validity and pin promoted model artifacts."""

import sqlalchemy as sa
from alembic import op


revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("auth_version", sa.Integer(), server_default=sa.text("0"), nullable=False))
    op.add_column("model_versions", sa.Column("artifact_sha256", sa.NVARCHAR(64)))


def downgrade() -> None:
    op.drop_column("model_versions", "artifact_sha256")
    op.drop_column("users", "auth_version", mssql_drop_default=True)
