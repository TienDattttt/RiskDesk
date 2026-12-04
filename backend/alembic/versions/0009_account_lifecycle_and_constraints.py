"""Add account lifecycle tokens, user activation columns, constraints, and audit/bankruptcy columns."""

import sqlalchemy as sa
from alembic import op

from app.db.base import BOOLEAN, TIMESTAMP, utc_timestamp


revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("password_set_at", TIMESTAMP, nullable=True))
    op.execute("UPDATE users SET password_set_at = created_at WHERE password_set_at IS NULL")
    op.add_column(
        "users",
        sa.Column("must_change_password", BOOLEAN, server_default=sa.false(), nullable=False),
    )
    op.create_check_constraint(
        "ck_users_role",
        "users",
        "role IN ('admin', 'analyst', 'viewer')",
    )

    op.create_check_constraint(
        "ck_model_versions_stage",
        "model_versions",
        "stage IN ('staging', 'production', 'archived')",
    )

    op.create_table(
        "account_tokens",
        sa.Column("id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("purpose", sa.NVARCHAR(32), nullable=False),
        sa.Column("token_hash", sa.NVARCHAR(64), nullable=False),
        sa.Column("expires_at", TIMESTAMP, nullable=False),
        sa.Column("used_at", TIMESTAMP, nullable=True),
        sa.Column("created_by", sa.Integer(), nullable=True),
        sa.Column("created_at", TIMESTAMP, server_default=utc_timestamp(), nullable=False),
        sa.CheckConstraint("purpose IN ('invite', 'password_reset')", name="ck_account_tokens_purpose"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_account_tokens_user_id_users")),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name=op.f("fk_account_tokens_created_by_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_account_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_account_tokens_token_hash")),
    )
    op.create_index("ix_account_tokens_user_purpose", "account_tokens", ["user_id", "purpose", "used_at"])

    op.add_column("bankruptcy_assessments", sa.Column("base_value", sa.Float(precision=53), nullable=True))
    op.add_column("bankruptcy_assessments", sa.Column("explanation_space", sa.NVARCHAR(32), nullable=True))
    op.add_column("bankruptcy_assessments", sa.Column("data_warnings_json", sa.NVARCHAR(), nullable=True))
    op.create_check_constraint(
        "ck_bankruptcy_assessments_data_warnings_json",
        "bankruptcy_assessments",
        "data_warnings_json IS NULL OR ISJSON(data_warnings_json, VALUE) = 1",
    )

    op.create_index("ix_audit_logs_user_created", "audit_logs", ["user_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_audit_logs_user_created", table_name="audit_logs")

    op.drop_constraint(
        "ck_bankruptcy_assessments_data_warnings_json", "bankruptcy_assessments", type_="check",
    )
    op.drop_column("bankruptcy_assessments", "data_warnings_json")
    op.drop_column("bankruptcy_assessments", "explanation_space")
    op.drop_column("bankruptcy_assessments", "base_value")

    op.drop_index("ix_account_tokens_user_purpose", table_name="account_tokens")
    op.drop_table("account_tokens")

    op.drop_constraint("ck_model_versions_stage", "model_versions", type_="check")
    op.drop_constraint("ck_users_role", "users", type_="check")
    op.drop_column("users", "must_change_password", mssql_drop_default=True)
    op.drop_column("users", "password_set_at")
