"""Create the portfolio monitoring schema.

Revision ID: 0001
Revises:
Create Date: 2026-11-28 14:41:34.864001
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mssql

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    timestamp = mssql.DATETIME2()
    timestamp_default = sa.text("SYSUTCDATETIME()")
    bit = mssql.BIT()

    def json_check(column: str, name: str, *, nullable: bool = False) -> sa.CheckConstraint:
        condition = f"ISJSON({column}, VALUE) = 1"
        if nullable:
            condition = f"{column} IS NULL OR {condition}"
        return sa.CheckConstraint(condition, name=name)

    op.create_table(
        'companies',
        sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column('ticker', sa.NVARCHAR(length=20), nullable=False),
        sa.Column('exchange', sa.NVARCHAR(length=10), nullable=False),
        sa.Column('name', sa.NVARCHAR(length=500), nullable=False),
        sa.Column('created_at', timestamp, server_default=timestamp_default, nullable=False),
        sa.Column('updated_at', timestamp, server_default=timestamp_default, nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_companies')),
        sa.UniqueConstraint('ticker', name=op.f('uq_companies_ticker'))
    )
    op.create_table(
        'users',
        sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column('email', sa.NVARCHAR(length=255), nullable=False),
        sa.Column('hashed_password', sa.NVARCHAR(length=255), nullable=False),
        sa.Column('full_name', sa.NVARCHAR(length=255), nullable=False),
        sa.Column('role', sa.NVARCHAR(length=50), nullable=False),
        sa.Column('is_active', bit, server_default=sa.text('1'), nullable=False),
        sa.Column('created_at', timestamp, server_default=timestamp_default, nullable=False),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_users')),
        sa.UniqueConstraint('email', name=op.f('uq_users_email'))
    )
    op.create_table(
        'alert_rules',
        sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column('name', sa.NVARCHAR(length=255), nullable=False),
        sa.Column('rule_type', sa.NVARCHAR(length=50), nullable=False),
        sa.Column('config', sa.NVARCHAR(), nullable=False),
        sa.Column('owner_id', sa.Integer(), nullable=False),
        sa.Column('is_active', bit, server_default=sa.text('1'), nullable=False),
        sa.Column('created_at', timestamp, server_default=timestamp_default, nullable=False),
    json_check('config', 'ck_alert_rules_config'),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id'], name=op.f('fk_alert_rules_owner_id_users')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_alert_rules'))
    )
    op.create_table(
        'audit_logs',
        sa.Column('id', sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=True),
        sa.Column('action', sa.NVARCHAR(length=100), nullable=False),
        sa.Column('entity_type', sa.NVARCHAR(length=100), nullable=False),
        sa.Column('entity_id', sa.NVARCHAR(length=255), nullable=True),
        sa.Column('payload', sa.NVARCHAR(), nullable=True),
        sa.Column('created_at', timestamp, server_default=timestamp_default, nullable=False),
        sa.Column('request_id', sa.NVARCHAR(length=128), nullable=True),
    json_check('payload', 'ck_audit_logs_payload', nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_audit_logs_user_id_users')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_audit_logs'))
    )
    op.create_table(
        'financial_features',
        sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column('company_id', sa.Integer(), nullable=False),
        sa.Column('fiscal_year', sa.Integer(), nullable=False),
        sa.Column('feature_data', sa.NVARCHAR(), nullable=False),
        sa.Column('created_at', timestamp, server_default=timestamp_default, nullable=False),
    json_check('feature_data', 'ck_financial_features_feature_data'),
        sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_financial_features_company_id_companies')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_financial_features')),
        sa.UniqueConstraint('company_id', 'fiscal_year', name='uq_financial_features_company_year')
    )
    op.create_table(
        'model_versions',
        sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column('version', sa.NVARCHAR(length=50), nullable=False),
        sa.Column('stage', sa.NVARCHAR(length=20), nullable=False),
        sa.Column('artifact_path', sa.NVARCHAR(length=2048), nullable=False),
        sa.Column('metrics', sa.NVARCHAR(), nullable=False),
        sa.Column('feature_names', sa.NVARCHAR(), nullable=False),
        sa.Column('threshold', sa.Float(precision=53), nullable=False),
        sa.Column('trained_at', timestamp, nullable=False),
        sa.Column('promoted_at', timestamp, nullable=True),
        sa.Column('promoted_by', sa.Integer(), nullable=True),
    json_check('feature_names', 'ck_model_versions_feature_names'),
    json_check('metrics', 'ck_model_versions_metrics'),
        sa.ForeignKeyConstraint(['promoted_by'], ['users.id'], name=op.f('fk_model_versions_promoted_by_users')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_model_versions')),
        sa.UniqueConstraint('version', name=op.f('uq_model_versions_version'))
    )
    op.create_table(
        'reports',
        sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column('report_type', sa.NVARCHAR(length=50), nullable=False),
        sa.Column('company_id', sa.Integer(), nullable=True),
        sa.Column('generated_by', sa.Integer(), nullable=False),
        sa.Column('file_path', sa.NVARCHAR(length=2048), nullable=False),
        sa.Column('model_version', sa.NVARCHAR(length=50), nullable=False),
        sa.Column('created_at', timestamp, server_default=timestamp_default, nullable=False),
        sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_reports_company_id_companies')),
        sa.ForeignKeyConstraint(['generated_by'], ['users.id'], name=op.f('fk_reports_generated_by_users')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_reports'))
    )
    op.create_table(
        'scores',
        sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column('company_id', sa.Integer(), nullable=False),
        sa.Column('fiscal_year', sa.Integer(), nullable=False),
        sa.Column('score', sa.Float(precision=53), nullable=False),
        sa.Column('prediction', bit, nullable=False),
        sa.Column('threshold', sa.Float(precision=53), nullable=False),
        sa.Column('model_version', sa.NVARCHAR(length=50), nullable=False),
        sa.Column('breakdown', sa.NVARCHAR(), nullable=True),
        sa.Column('scored_at', timestamp, server_default=timestamp_default, nullable=False),
    json_check('breakdown', 'ck_scores_breakdown', nullable=True),
        sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_scores_company_id_companies')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_scores')),
        sa.UniqueConstraint('company_id', 'fiscal_year', 'model_version', name='uq_scores_company_year_model')
    )
    op.create_index('ix_scores_year_model_score', 'scores', ['fiscal_year', 'model_version', 'score'], unique=False)
    op.create_table(
        'screening_views',
        sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column('name', sa.NVARCHAR(length=255), nullable=False),
        sa.Column('filters', sa.NVARCHAR(), nullable=False),
        sa.Column('owner_id', sa.Integer(), nullable=False),
        sa.Column('created_at', timestamp, server_default=timestamp_default, nullable=False),
    json_check('filters', 'ck_screening_views_filters'),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id'], name=op.f('fk_screening_views_owner_id_users')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_screening_views'))
    )
    op.create_table(
        'watchlists',
        sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column('name', sa.NVARCHAR(length=255), nullable=False),
        sa.Column('description', sa.NVARCHAR(), nullable=True),
        sa.Column('owner_id', sa.Integer(), nullable=False),
        sa.Column('created_at', timestamp, server_default=timestamp_default, nullable=False),
        sa.ForeignKeyConstraint(['owner_id'], ['users.id'], name=op.f('fk_watchlists_owner_id_users')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_watchlists'))
    )
    op.create_table(
        'alerts',
        sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column('rule_id', sa.Integer(), nullable=False),
        sa.Column('company_id', sa.Integer(), nullable=False),
        sa.Column('triggered_at', timestamp, server_default=timestamp_default, nullable=False),
        sa.Column('severity', sa.NVARCHAR(length=20), nullable=False),
        sa.Column('payload', sa.NVARCHAR(), nullable=False),
        sa.Column('is_read', bit, server_default=sa.text('0'), nullable=False),
        sa.Column('acknowledged_by', sa.Integer(), nullable=True),
        sa.Column('acknowledged_at', timestamp, nullable=True),
    json_check('payload', 'ck_alerts_payload'),
        sa.ForeignKeyConstraint(['acknowledged_by'], ['users.id'], name=op.f('fk_alerts_acknowledged_by_users')),
        sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_alerts_company_id_companies')),
        sa.ForeignKeyConstraint(['rule_id'], ['alert_rules.id'], name=op.f('fk_alerts_rule_id_alert_rules')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_alerts'))
    )
    op.create_table(
        'watchlist_items',
        sa.Column('id', sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column('watchlist_id', sa.Integer(), nullable=False),
        sa.Column('company_id', sa.Integer(), nullable=False),
        sa.Column('note', sa.NVARCHAR(), nullable=True),
        sa.Column('status', sa.NVARCHAR(length=50), nullable=False),
        sa.Column('assigned_to', sa.Integer(), nullable=True),
        sa.Column('added_at', timestamp, server_default=timestamp_default, nullable=False),
        sa.Column('updated_at', timestamp, server_default=timestamp_default, nullable=False),
        sa.ForeignKeyConstraint(['assigned_to'], ['users.id'], name=op.f('fk_watchlist_items_assigned_to_users')),
        sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_watchlist_items_company_id_companies')),
        sa.ForeignKeyConstraint(['watchlist_id'], ['watchlists.id'], name=op.f('fk_watchlist_items_watchlist_id_watchlists')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_watchlist_items')),
        sa.UniqueConstraint('watchlist_id', 'company_id', name='uq_watchlist_items_watchlist_company')
    )


def downgrade() -> None:
    op.drop_table('watchlist_items')
    op.drop_table('alerts')
    op.drop_table('watchlists')
    op.drop_table('screening_views')
    op.drop_table('scores')
    op.drop_table('reports')
    op.drop_table('model_versions')
    op.drop_table('financial_features')
    op.drop_table('audit_logs')
    op.drop_table('alert_rules')
    op.drop_table('users')
    op.drop_table('companies')
