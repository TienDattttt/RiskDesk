"""Add multi-family governance constraints, score revisions, bankruptcy history, and secondary indexes."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mssql

from app.db.base import BOOLEAN, TIMESTAMP, utc_timestamp


revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def _json_check(column: str, name: str, *, nullable: bool = False) -> sa.CheckConstraint:
    condition = f"ISJSON({column}, VALUE) = 1"
    if nullable:
        condition = f"{column} IS NULL OR {condition}"
    return sa.CheckConstraint(condition, name=name)


def upgrade() -> None:
    op.add_column(
        "model_versions",
        sa.Column("model_family", sa.NVARCHAR(32), server_default=sa.text("'vn_distress'"), nullable=False),
    )
    op.add_column("model_versions", sa.Column("rolled_back_at", TIMESTAMP, nullable=True))
    op.execute(
        "UPDATE model_versions SET artifact_sha256 = REPLICATE('0', 64) WHERE artifact_sha256 IS NULL"
    )
    op.alter_column("model_versions", "artifact_sha256", existing_type=sa.NVARCHAR(64), nullable=False)
    op.create_check_constraint(
        "ck_model_versions_model_family",
        "model_versions",
        "model_family IN ('vn_distress', 'us_bankruptcy')",
    )
    op.create_index(
        "ux_model_versions_single_production",
        "model_versions",
        ["model_family", "stage"],
        unique=True,
        mssql_where=sa.text("stage = 'production'"),
    )

    op.add_column(
        "scores",
        sa.Column("run_purpose", sa.NVARCHAR(20), server_default=sa.text("'production'"), nullable=False),
    )
    op.add_column("scores", sa.Column("current_interest_shortfall", BOOLEAN, nullable=True))
    op.create_check_constraint(
        "ck_scores_run_purpose",
        "scores",
        "run_purpose IN ('production', 'shadow')",
    )
    op.create_index("ix_scores_version_year_company", "scores", ["model_version", "fiscal_year", "company_id"])
    op.create_index("ix_scores_company_year_scored_at", "scores", ["company_id", "fiscal_year", "scored_at"])

    op.create_table(
        "score_revisions",
        sa.Column("id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("company_id", sa.Integer(), nullable=False),
        sa.Column("fiscal_year", sa.Integer(), nullable=False),
        sa.Column("model_version", sa.NVARCHAR(50), nullable=False),
        sa.Column("run_purpose", sa.NVARCHAR(20), server_default=sa.text("'production'"), nullable=False),
        sa.Column("score", sa.Float(precision=53), nullable=False),
        sa.Column("prediction", mssql.BIT(), nullable=False),
        sa.Column("threshold", sa.Float(precision=53), nullable=False),
        sa.Column("current_interest_shortfall", mssql.BIT(), nullable=True),
        sa.Column("breakdown", sa.NVARCHAR(), nullable=True),
        sa.Column("scored_at", TIMESTAMP, nullable=False),
        sa.Column("superseded_at", TIMESTAMP, server_default=utc_timestamp(), nullable=False),
        sa.Column("batch_id", sa.NVARCHAR(36), nullable=True),
        _json_check("breakdown", "ck_score_revisions_breakdown", nullable=True),
        sa.CheckConstraint("run_purpose IN ('production', 'shadow')", name="ck_score_revisions_run_purpose"),
        sa.ForeignKeyConstraint(["company_id"], ["companies.id"], name=op.f("fk_score_revisions_company_id_companies")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_score_revisions")),
    )
    op.create_index(
        "ix_score_revisions_lookup",
        "score_revisions",
        ["company_id", "fiscal_year", "model_version", "superseded_at"],
    )

    op.create_table(
        "bankruptcy_assessments",
        sa.Column("id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("display_name", sa.NVARCHAR(120), server_default=sa.text("''"), nullable=False),
        sa.Column("report_year", sa.Integer(), nullable=False),
        sa.Column("target_year", sa.Integer(), nullable=False),
        sa.Column("market", sa.NVARCHAR(16), server_default=sa.text("'US'"), nullable=False),
        sa.Column("input_unit", sa.NVARCHAR(32), server_default=sa.text("'dataset_native'"), nullable=False),
        sa.Column("model_version", sa.NVARCHAR(50), nullable=False),
        sa.Column("artifact_sha256", sa.NVARCHAR(64), nullable=False),
        sa.Column("score", sa.Float(precision=53), nullable=False),
        sa.Column("prediction", mssql.BIT(), nullable=False),
        sa.Column("threshold_used", sa.Float(precision=53), nullable=False),
        sa.Column("altman_z", sa.Float(precision=53), nullable=True),
        sa.Column("altman_zone", sa.NVARCHAR(20), nullable=True),
        sa.Column("calibrated", mssql.BIT(), server_default=sa.text("0"), nullable=False),
        sa.Column("features_json", sa.NVARCHAR(), nullable=False),
        sa.Column("contributions_json", sa.NVARCHAR(), nullable=False),
        sa.Column("created_at", TIMESTAMP, server_default=utc_timestamp(), nullable=False),
        _json_check("features_json", "ck_bankruptcy_assessments_features_json"),
        _json_check("contributions_json", "ck_bankruptcy_assessments_contributions_json"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_bankruptcy_assessments_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bankruptcy_assessments")),
    )
    op.create_index(
        "ix_bankruptcy_assessments_user_created",
        "bankruptcy_assessments",
        ["user_id", "created_at"],
    )

    op.add_column("alerts", sa.Column("trigger_fingerprint", sa.NVARCHAR(128), nullable=True))
    op.create_index("ix_alerts_inbox", "alerts", ["rule_id", "triggered_at"])
    op.create_index("ix_alerts_assignee", "alerts", ["assigned_to", "triggered_at"])
    op.create_index("ix_alerts_company", "alerts", ["company_id"])

    op.create_index("ix_audit_logs_created", "audit_logs", ["created_at", "id"])
    op.create_index("ix_audit_logs_action_entity", "audit_logs", ["action", "entity_id"])
    op.create_index("ix_reports_owner_created", "reports", ["generated_by", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_reports_owner_created", table_name="reports")
    op.drop_index("ix_audit_logs_action_entity", table_name="audit_logs")
    op.drop_index("ix_audit_logs_created", table_name="audit_logs")

    op.drop_index("ix_alerts_company", table_name="alerts")
    op.drop_index("ix_alerts_assignee", table_name="alerts")
    op.drop_index("ix_alerts_inbox", table_name="alerts")
    op.drop_column("alerts", "trigger_fingerprint")

    op.drop_index("ix_bankruptcy_assessments_user_created", table_name="bankruptcy_assessments")
    op.drop_table("bankruptcy_assessments")

    op.drop_index("ix_score_revisions_lookup", table_name="score_revisions")
    op.drop_table("score_revisions")

    op.drop_index("ix_scores_company_year_scored_at", table_name="scores")
    op.drop_index("ix_scores_version_year_company", table_name="scores")
    op.drop_constraint("ck_scores_run_purpose", "scores", type_="check")
    op.drop_column("scores", "current_interest_shortfall")
    op.drop_column("scores", "run_purpose", mssql_drop_default=True)

    op.drop_index("ux_model_versions_single_production", table_name="model_versions")
    op.drop_constraint("ck_model_versions_model_family", "model_versions", type_="check")
    op.alter_column("model_versions", "artifact_sha256", existing_type=sa.NVARCHAR(64), nullable=True)
    op.drop_column("model_versions", "rolled_back_at")
    op.drop_column("model_versions", "model_family", mssql_drop_default=True)
