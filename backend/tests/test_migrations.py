from io import StringIO
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory


def migration_config(output):
    config = Config(Path(__file__).resolve().parents[1] / "alembic.ini", output_buffer=output)
    config.attributes["database_url"] = (
        "mssql+pyodbc://offline/migration_compile?driver=ODBC+Driver+18+for+SQL+Server"
    )
    return config


def test_migration_history_has_one_head_and_all_published_revisions():
    script = ScriptDirectory.from_config(migration_config(StringIO()))
    assert len(script.get_heads()) == 1, "Migrations must have exactly one upgrade head"
    assert {revision.revision for revision in script.walk_revisions()} >= {
        "0001", "0002", "0003", "0004", "0005", "0006", "0007", "0008", "0009",
    }


@pytest.mark.parametrize(("revision", "expected_sql"), [
    ("0001", "CREATE TABLE companies"),
    ("0002", "CREATE TABLE watchlist_views"),
    ("0003", "CREATE UNIQUE INDEX ux_alerts_batch_rule_company"),
    ("0004", "ALTER TABLE reports ADD details NVARCHAR(max) NULL"),
    ("0005", "ALTER TABLE users ADD auth_version INTEGER NOT NULL DEFAULT 0"),
    ("0006", "UPDATE companies SET name=company_names.name"),
    ("0007", "DELETE FROM model_versions"),
    ("0008", "CREATE TABLE score_revisions"),
    ("0009", "CREATE TABLE account_tokens"),
])
def test_each_migration_emits_its_schema_or_data_change_offline(revision, expected_sql):
    output = StringIO()
    config = migration_config(output)
    script = ScriptDirectory.from_config(config)
    previous = script.get_revision(revision).down_revision or "base"

    command.upgrade(config, f"{previous}:{revision}", sql=True)

    assert expected_sql in output.getvalue()


def test_offline_upgrade_compiles_complete_sql_server_schema_to_single_head():
    output = StringIO()
    config = migration_config(output)
    script = ScriptDirectory.from_config(config)

    command.upgrade(config, "base:head", sql=True)

    sql = output.getvalue()
    for table in (
        "companies", "users", "financial_features", "model_versions", "scores", "score_revisions",
        "bankruptcy_assessments", "reports", "audit_logs", "alert_rules", "alerts", "watchlists",
        "watchlist_items", "screening_views", "watchlist_views", "account_tokens",
    ):
        assert f"CREATE TABLE {table} (" in sql
    assert "IDENTITY" in sql
    assert "DATETIME2" in sql
    assert "ISJSON" in sql
    assert "WHERE batch_id IS NOT NULL" in sql
    assert "ADD artifact_sha256 NVARCHAR(64) NULL" in sql
    assert "UPDATE companies SET name=company_names.name" in sql
    assert "UPDATE users SET is_active = 0, auth_version = auth_version + 1" in sql
    assert f"version_num='{script.get_current_head()}'" in sql
