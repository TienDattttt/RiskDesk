import json
import os
import subprocess
import sys
from io import StringIO
from pathlib import Path

from alembic import command
from alembic.config import Config
import pytest
from sqlalchemy import insert, inspect, text
from sqlalchemy.exc import IntegrityError


TABLES = {
    "companies", "financial_features", "scores", "score_revisions", "bankruptcy_assessments",
    "watchlists", "watchlist_items", "alert_rules", "alerts", "screening_views", "reports",
    "users", "account_tokens", "audit_logs", "model_versions", "watchlist_views",
}


def migration_config(connection=None):
    config = Config(Path(__file__).resolve().parents[2] / "alembic.ini")
    if connection is not None:
        config.attributes["connection"] = connection
    return config


@pytest.fixture
def migration_database(database):
    try:
        yield database
    finally:
        with database.connect() as connection:
            command.downgrade(migration_config(connection), "base")


def test_migrations_round_trip(migration_database):
    from app.db.base import Base

    database = migration_database
    with database.connect() as connection:
        config = migration_config(connection)
        command.upgrade(config, "head")
        assert set(inspect(connection).get_table_names()) == TABLES | {"alembic_version"}
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == "0009"
        connection.commit()
        command.check(config)
        connection.commit()

        company = text("INSERT INTO companies (ticker, exchange, name) VALUES (:ticker, 'HOSE', :name)")
        connection.execute(company, {"ticker": "MẪU", "name": "Công ty Cổ phần Ánh Dương"})
        company_id, name, created_at = connection.execute(
            text("SELECT id, name, created_at FROM companies")
        ).one()
        assert company_id == 1 and name == "Công ty Cổ phần Ánh Dương" and created_at
        feature = text(
            "INSERT INTO financial_features (company_id, fiscal_year, feature_data) "
            "VALUES (:company, 2025, :features)"
        )
        features = json.dumps({"ghi_chú": "dữ liệu tài chính " * 500}, ensure_ascii=False)
        connection.execute(feature, {"company": company_id, "features": features})
        assert connection.scalar(text("SELECT feature_data FROM financial_features")) == features
        connection.commit()

        for invalid in (
            {"company": company_id, "features": "invalid"},
            {"company": company_id, "features": "{}"},
            {"company": company_id + 1, "features": "{}"},
        ):
            with pytest.raises(IntegrityError):
                connection.execute(feature, invalid)
            connection.rollback()

        scores = Base.metadata.tables["scores"]
        batch = [
            {"company_id": company_id, "fiscal_year": year, "score": 0.8, "prediction": True,
             "threshold": 0.5, "model_version": "phiên-bản-1", "breakdown": breakdown}
            for year, breakdown in ((2024, features), (2025, features), (2026, None))
        ]
        connection.execute(insert(scores), batch)
        assert connection.scalars(text("SELECT breakdown FROM scores ORDER BY fiscal_year")).all() == [
            features, features, None,
        ]
        connection.commit()
        with pytest.raises(IntegrityError):
            connection.execute(insert(scores), batch[0])
        connection.rollback()

        assert database.pool.size() == 10
        assert database.dialect.fast_executemany
        assert int(connection.scalar(text("SELECT SERVERPROPERTY('ProductMajorVersion')"))) >= 16
        columns = connection.execute(text(
            "SELECT TABLE_NAME, COLUMN_NAME, DATA_TYPE, CHARACTER_MAXIMUM_LENGTH "
            "FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_NAME <> 'alembic_version'"
        )).all()
        assert not {"varchar", "ntext", "text", "datetime"} & {row.DATA_TYPE for row in columns}
        assert ("financial_features", "feature_data", "nvarchar", -1) in columns
        assert ("scores", "prediction", "bit", None) in columns
        assert ("scores", "scored_at", "datetime2", None) in columns
        assert ("reports", "model_version", "nvarchar", -1) in columns
        assert ("users", "auth_version", "int", None) in columns
        assert ("model_versions", "artifact_sha256", "nvarchar", 64) in columns
        assert ("model_versions", "model_family", "nvarchar", 32) in columns
        assert ("model_versions", "rolled_back_at", "datetime2", None) in columns
        assert ("scores", "run_purpose", "nvarchar", 20) in columns
        assert ("scores", "current_interest_shortfall", "bit", None) in columns
        assert ("alerts", "trigger_fingerprint", "nvarchar", 128) in columns
        assert ("audit_logs", "id", "bigint", None) in columns
        assert connection.scalar(text("SELECT COLUMNPROPERTY(OBJECT_ID('audit_logs'), 'id', 'IsIdentity')")) == 1
        connection.commit()

        command.downgrade(config, "base")
        assert set(inspect(connection).get_table_names()) <= {"alembic_version"}
        if inspect(connection).has_table("alembic_version"):
            assert connection.scalar(text("SELECT COUNT(*) FROM alembic_version")) == 0
        connection.commit()
        command.upgrade(config, "head")
        assert set(inspect(connection).get_table_names()) == TABLES | {"alembic_version"}
        connection.commit()

def test_demo_retirement_preserves_other_users_and_model_versions(migration_database):
    with migration_database.begin() as connection:
        config = migration_config(connection)
        command.upgrade(config, "0006")
        connection.execute(text("""
            INSERT INTO users (email, full_name, role, hashed_password)
            VALUES ('admin@example.test', N'Quản trị viên mẫu', 'admin', 'unused'),
                   ('operator@example.test', N'Quản trị viên', 'admin', 'unused')
        """))
        connection.execute(text("""
            INSERT INTO model_versions (version, stage, artifact_path, metrics, feature_names, threshold, trained_at)
            VALUES ('demo-v1', 'development', 'demo/financial-distress.joblib', '{}', '[]', 0.5, SYSUTCDATETIME()),
                   ('production-v1', 'production', 'custom/model.joblib', '{}', '[]', 0.5, SYSUTCDATETIME())
        """))
        command.upgrade(config, "head")
        users = connection.execute(text("SELECT email, is_active, auth_version FROM users ORDER BY email")).all()
        assert users == [("admin@example.test", False, 1), ("operator@example.test", True, 0)]
        assert connection.scalars(text("SELECT version FROM model_versions")).all() == ["production-v1"]


def test_offline_mssql_ddl():
    from app.db.base import Base

    output = StringIO()
    config = migration_config()
    config.output_buffer = output
    config.attributes["database_url"] = "mssql+pyodbc://"
    command.upgrade(config, "head", sql=True)
    sql = output.getvalue().upper()
    assert sql.count("CREATE TABLE ") == len(TABLES) + 1
    for expression in (
        "NVARCHAR(MAX)", "DATETIME2", "PREDICTION BIT", "BIGINT NOT NULL IDENTITY",
        "ISJSON(FEATURE_DATA, VALUE)",
        "ISJSON(DETAILS, VALUE)",
    ):
        assert expression in sql
    assert set(Base.metadata.tables) == TABLES
    assert sql.count("ISJSON(") == 14


def test_watchlist_migration_preserves_existing_lists(migration_database):
    with migration_database.connect() as connection:
        config = migration_config(connection)
        command.upgrade(config, "0001")
        connection.execute(text(
            "INSERT INTO users (email, hashed_password, full_name, role) "
            "VALUES ('legacy@example.test', 'unused', 'Legacy owner', 'analyst')"
        ))
        connection.execute(text("INSERT INTO companies (ticker, name, exchange) VALUES ('AAA', 'AAA', 'HOSE')"))
        connection.execute(text("INSERT INTO watchlists (owner_id, name) VALUES (1, N'Danh sách cũ')"))
        connection.execute(text(
            "INSERT INTO watchlist_items (watchlist_id, company_id, status, note) "
            "VALUES (1, 1, 'monitoring', N'Ghi chú cũ')"
        ))
        connection.commit()
        command.upgrade(config, "head")
        assert connection.execute(text("SELECT name, is_active FROM watchlists")).one() == ("Danh sách cũ", True)
        assert connection.scalar(text("SELECT note FROM watchlist_items")) == "Ghi chú cũ"
        assert connection.scalar(text("SELECT COUNT(*) FROM watchlist_views")) == 0
        connection.commit()
        command.downgrade(config, "0001")
        assert not inspect(connection).has_table("watchlist_views")
        assert connection.scalar(text("SELECT name FROM watchlists")) == "Danh sách cũ"
        connection.commit()


def test_company_name_migration_backfills_ticker_only_names(migration_database):
    with migration_database.connect() as connection:
        config = migration_config(connection)
        command.upgrade(config, "0005")
        connection.execute(text(
            "INSERT INTO companies (ticker, name, exchange) VALUES "
            "('AAA', ' aaa ', 'HOSE'), ('AAM', N'Tên đã xác minh', 'HOSE'), ('ZZZ', 'ZZZ', 'HNX')"
        ))
        company_id = connection.scalar(text("SELECT id FROM companies WHERE ticker = 'AAA'"))
        connection.commit()

        command.upgrade(config, "head")

        assert connection.execute(text("SELECT ticker, name FROM companies ORDER BY ticker")).all() == [
            ("AAA", "Công ty Cổ phần Nhựa An Phát Xanh"), ("AAM", "Tên đã xác minh"), ("ZZZ", "ZZZ"),
        ]
        assert connection.scalar(text("SELECT id FROM companies WHERE ticker = 'AAA'")) == company_id
        connection.commit()


def test_alert_migration_keeps_legacy_rules_and_repeated_alerts(migration_database):
    with migration_database.connect() as connection:
        config = migration_config(connection)
        command.upgrade(config, "0002")
        connection.execute(text(
            "INSERT INTO users (email, hashed_password, full_name, role) "
            "VALUES ('alerts@example.test', 'unused', 'Alert owner', 'analyst')"
        ))
        connection.execute(text("INSERT INTO companies (ticker, name, exchange) VALUES ('AAA', 'AAA', 'HOSE')"))
        connection.execute(text(
            "INSERT INTO alert_rules (owner_id, name, rule_type, config) "
            "VALUES (1, N'Cảnh báo cũ', 'threshold', '{}')"
        ))
        connection.execute(text(
            "INSERT INTO alerts (rule_id, company_id, severity, payload) VALUES "
            "(1, 1, 'medium', '{}'), (1, 1, 'medium', '{}')"
        ))
        connection.commit()

        command.upgrade(config, "head")
        assert connection.execute(text("SELECT name, watchlist_id, deleted_at FROM alert_rules")).one() == (
            "Cảnh báo cũ", None, None,
        )
        assert connection.execute(text("SELECT batch_id, assigned_to, severity FROM alerts")).all() == [
            (None, None, "medium"), (None, None, "medium"),
        ]
        connection.commit()
        command.downgrade(config, "0002")
        assert connection.scalar(text("SELECT COUNT(*) FROM alerts")) == 2
        connection.commit()


def test_score_model_can_write_without_importing_alembic(database):
    from app.modules.companies.models import Company
    from app.modules.scores.models import Score

    try:
        subprocess.run(
            [sys.executable, "-c", """
import os

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.session import create_database_engine
from app.modules.companies.models import Company
from app.modules.scores.models import Score

engine = create_database_engine(os.environ['MSSQL_TEST_DATABASE_URL'])
Score.metadata.create_all(engine, tables=[Company.__table__, Score.__table__])
with Session(engine) as session, session.begin():
    session.execute(text("INSERT INTO companies (ticker, exchange, name) VALUES ('A', 'HOSE', 'A')"))
    score = Score(company_id=1, fiscal_year=2025, score=0.7, prediction=True,
                  threshold=0.5, model_version='v1')
    session.add(score)
    session.flush()
    assert score.id == 1
"""],
            cwd=Path(__file__).resolve().parents[2],
            env={**os.environ, "MSSQL_TEST_DATABASE_URL": database.url.render_as_string(hide_password=False)},
            check=True,
        )
    finally:
        Score.metadata.drop_all(database, tables=[Score.__table__, Company.__table__])


def test_0008_governance_upgrade_constraints_and_downgrade(migration_database):
    with migration_database.connect() as connection:
        config = migration_config(connection)
        command.upgrade(config, "0007")
        connection.execute(text(
            "INSERT INTO users (email, hashed_password, full_name, role) "
            "VALUES ('gov@example.test', 'unused', 'Gov Owner', 'admin')"
        ))
        connection.execute(text("INSERT INTO companies (ticker, name, exchange) VALUES ('GOV', 'Gov Co', 'HOSE')"))
        connection.execute(text("""
            INSERT INTO model_versions (version, stage, artifact_path, artifact_sha256, metrics, feature_names, threshold, trained_at)
            VALUES ('vn-prod-v1', 'production', 'vn/v1.joblib', NULL, '{}', '[]', 0.5, SYSUTCDATETIME())
        """))
        connection.execute(text("""
            INSERT INTO scores (company_id, fiscal_year, score, prediction, threshold, model_version)
            VALUES (1, 2025, 0.42, 0, 0.5, 'vn-prod-v1')
        """))
        connection.commit()

        command.upgrade(config, "0008")
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == "0008"
        connection.commit()

        family, digest = connection.execute(
            text("SELECT model_family, artifact_sha256 FROM model_versions WHERE version = 'vn-prod-v1'")
        ).one()
        assert family == "vn_distress"
        assert digest == "0" * 64
        assert connection.execute(
            text("SELECT run_purpose, current_interest_shortfall FROM scores WHERE model_version = 'vn-prod-v1'")
        ).one() == ("production", None)

        # Filtered unique index blocks a second production model in the same family,
        # while allowing one production model in us_bankruptcy simultaneously.
        with pytest.raises(IntegrityError):
            connection.execute(text("""
                INSERT INTO model_versions
                    (version, model_family, stage, artifact_path, artifact_sha256, metrics, feature_names, threshold, trained_at)
                VALUES
                    ('vn-prod-v2', 'vn_distress', 'production', 'vn/v2.joblib', :sha, '{}', '[]', 0.5, SYSUTCDATETIME())
            """), {"sha": "a" * 64})
        connection.rollback()

        connection.execute(text("""
            INSERT INTO model_versions
                (version, model_family, stage, artifact_path, artifact_sha256, metrics, feature_names, threshold, trained_at)
            VALUES
                ('us-prod-v1', 'us_bankruptcy', 'production', 'us/v1.joblib', :sha, '{}', '[]', 0.1, SYSUTCDATETIME())
        """), {"sha": "b" * 64})
        connection.commit()

        with pytest.raises(IntegrityError):
            connection.execute(text("""
                INSERT INTO model_versions
                    (version, model_family, stage, artifact_path, artifact_sha256, metrics, feature_names, threshold, trained_at)
                VALUES
                    ('bad-fam', 'invalid_family', 'staging', 'x.joblib', :sha, '{}', '[]', 0.5, SYSUTCDATETIME())
            """), {"sha": "c" * 64})
        connection.rollback()

        with pytest.raises(IntegrityError):
            connection.execute(text("""
                INSERT INTO scores (company_id, fiscal_year, score, prediction, threshold, model_version, run_purpose)
                VALUES (1, 2024, 0.3, 0, 0.5, 'vn-prod-v1', 'invalid_purpose')
            """))
        connection.rollback()

        connection.execute(text("DELETE FROM model_versions WHERE version = 'us-prod-v1'"))
        connection.commit()
        command.downgrade(config, "0007")
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == "0007"
        assert connection.scalar(text("SELECT COUNT(*) FROM scores WHERE model_version = 'vn-prod-v1'")) == 1
        connection.commit()

        command.upgrade(config, "0008")
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == "0008"
        connection.commit()


def test_0009_account_lifecycle_upgrade_constraints_and_downgrade(migration_database):
    with migration_database.connect() as connection:
        config = migration_config(connection)
        command.upgrade(config, "0008")
        connection.execute(text(
            "INSERT INTO users (email, hashed_password, full_name, role, created_at) "
            "VALUES ('legacy09@example.test', 'unused', 'Legacy 09', 'analyst', '2025-02-01T12:00:00')"
        ))
        connection.execute(text("""
            INSERT INTO model_versions
                (version, model_family, stage, artifact_path, artifact_sha256, metrics, feature_names, threshold, trained_at)
            VALUES
                ('vn-09-v1', 'vn_distress', 'staging', 'vn/v1.joblib', :sha, '{}', '[]', 0.5, SYSUTCDATETIME())
        """), {"sha": "a" * 64})
        connection.commit()

        command.upgrade(config, "head")
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == "0009"
        connection.commit()
        command.check(config)
        connection.commit()

        user_id, pw_set_at, created_at, must_change = connection.execute(
            text("SELECT id, password_set_at, created_at, must_change_password FROM users WHERE email = 'legacy09@example.test'")
        ).one()
        assert pw_set_at == created_at
        assert must_change is False

        with pytest.raises(IntegrityError):
            connection.execute(text(
                "INSERT INTO users (email, hashed_password, full_name, role) "
                "VALUES ('badrole@example.test', 'unused', 'Bad Role', 'superadmin')"
            ))
        connection.rollback()

        with pytest.raises(IntegrityError):
            connection.execute(text("""
                INSERT INTO model_versions
                    (version, model_family, stage, artifact_path, artifact_sha256, metrics, feature_names, threshold, trained_at)
                VALUES
                    ('bad-stage', 'vn_distress', 'development', 'x.joblib', :sha, '{}', '[]', 0.5, SYSUTCDATETIME())
            """), {"sha": "b" * 64})
        connection.rollback()

        connection.execute(text("""
            INSERT INTO account_tokens (user_id, purpose, token_hash, expires_at, created_by)
            VALUES (:uid, 'invite', :th, DATEADD(day, 1, SYSUTCDATETIME()), :uid)
        """), {"uid": user_id, "th": "c" * 64})
        connection.commit()

        with pytest.raises(IntegrityError):
            connection.execute(text("""
                INSERT INTO account_tokens (user_id, purpose, token_hash, expires_at)
                VALUES (:uid, 'invalid_purpose', :th, DATEADD(day, 1, SYSUTCDATETIME()))
            """), {"uid": user_id, "th": "d" * 64})
        connection.rollback()

        connection.execute(text("""
            INSERT INTO bankruptcy_assessments
                (user_id, report_year, target_year, model_version, artifact_sha256, score, prediction,
                 threshold_used, features_json, contributions_json, base_value, explanation_space, data_warnings_json)
            VALUES
                (:uid, 2024, 2025, 'us-v1', :sha, 0.25, 0, 0.5, '{}', '[]', -1.2, 'log_odds', '["missing_x5"]')
        """), {"uid": user_id, "sha": "e" * 64})
        connection.commit()

        with pytest.raises(IntegrityError):
            connection.execute(text("""
                INSERT INTO bankruptcy_assessments
                    (user_id, report_year, target_year, model_version, artifact_sha256, score, prediction,
                     threshold_used, features_json, contributions_json, data_warnings_json)
                VALUES
                    (:uid, 2024, 2025, 'us-v1', :sha, 0.25, 0, 0.5, '{}', '[]', 'not-json')
            """), {"uid": user_id, "sha": "f" * 64})
        connection.rollback()

        indexes = {idx["name"] for idx in inspect(connection).get_indexes("audit_logs")}
        assert "ix_audit_logs_user_created" in indexes

        command.downgrade(config, "0008")
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == "0008"
        assert not inspect(connection).has_table("account_tokens")
        connection.commit()

        command.upgrade(config, "head")
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == "0009"
        connection.commit()
