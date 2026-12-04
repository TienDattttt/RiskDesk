import hashlib
import json
import os
from secrets import token_hex

import joblib
import pandas as pd
import pyodbc
import pytest
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from redis import Redis
from sqlalchemy import URL, inspect, make_url, text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import hash_password
from app.db.base import Base
from app.db.session import create_database_engine
from app.modules.audit.models import AuditLog
from app.modules.bankruptcy.models import BankruptcyAssessment
from app.modules.companies.models import Company, FinancialFeature
from app.modules.model_versions.models import ModelVersion
from app.modules.scores.models import Score, ScoreRevision
from app.modules.users.models import User

FIXTURE_PASSWORD = "test-fixture-password"
ODBC_DRIVER = "ODBC Driver 18 for SQL Server"


@pytest.fixture(scope="session")
def sql_server_url():
    if url := os.getenv("MSSQL_TEST_DATABASE_URL"):
        parsed = make_url(url)
        if parsed.drivername != "mssql+pyodbc" or not parsed.database:
            pytest.fail("MSSQL_TEST_DATABASE_URL must target a disposable mssql+pyodbc database.")
        app_database = make_url(Settings().database_url).database
        protected = {
            "master", "model", "msdb", "tempdb", "fin_distress", "fin_distress_mlflow",
            app_database, f"{app_database}_mlflow",
        }
        if parsed.database.casefold() in {name.casefold() for name in protected if name}:
            pytest.fail("MSSQL_TEST_DATABASE_URL must not target an application or system database.")
        yield parsed
        return

    if ODBC_DRIVER not in pyodbc.drivers():
        pytest.skip(f"Install {ODBC_DRIVER} or configure MSSQL_TEST_DATABASE_URL.")
    docker = pytest.importorskip("docker")
    containers = pytest.importorskip("testcontainers.core.container")
    waiting = pytest.importorskip("testcontainers.core.wait_strategies")
    try:
        server = containers.DockerContainer("mcr.microsoft.com/mssql/server:2022-latest")
    except (docker.errors.DockerException, OSError):
        pytest.skip("Docker is unavailable. Set MSSQL_TEST_DATABASE_URL to a disposable SQL Server database.")

    password = f"LocalSchema!{token_hex(16)}"
    sqlcmd = [
        "sh", "-ec",
        'SQLCMDPASSWORD="$MSSQL_SA_PASSWORD" exec /opt/mssql-tools18/bin/sqlcmd '
        '-S localhost -U sa -C -b -l 3 -Q "$1"',
        "sqlcmd",
    ]
    server.with_env("ACCEPT_EULA", "Y").with_env("MSSQL_PID", "Developer")
    server.with_env("MSSQL_SA_PASSWORD", password).with_exposed_ports(1433)
    server.waiting_for(waiting.ExecWaitStrategy([*sqlcmd, "SELECT 1"]).with_startup_timeout(120))
    with server:
        result = server.exec([*sqlcmd, "CREATE DATABASE schema_test"])
        assert result.exit_code == 0, result.output
        yield URL.create(
            "mssql+pyodbc", username="sa", password=password,
            host=server.get_container_host_ip(), port=int(server.get_exposed_port(1433)),
            database="schema_test", query={"driver": ODBC_DRIVER, "TrustServerCertificate": "yes"},
        )


@pytest.fixture
def database(sql_server_url):
    engine = create_database_engine(sql_server_url)
    try:
        with engine.connect() as connection:
            tables = set(inspect(connection).get_table_names())
            assert tables <= {"alembic_version"}, "Tests require an empty disposable database"
            if "alembic_version" in tables:
                assert connection.scalar(text("SELECT COUNT(*) FROM alembic_version")) == 0
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def model_file(tmp_path):
    training = pd.DataFrame({"leverage": [0.1, 0.2, 0.8, 0.9], "liquidity": [2, 2, 1, 1]})
    pipeline = make_pipeline(StandardScaler(), LogisticRegression()).fit(training, [0, 0, 1, 1])
    path = tmp_path / "model.pkl"
    joblib.dump({"pipeline": pipeline, "threshold": 0.7}, path)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    path.with_name("checksums.sha256").write_text(f"{digest}  {path.name}\n", encoding="utf-8")
    path.with_suffix(".metadata.json").write_text(
        json.dumps({"model_version": "test-v1"}), encoding="utf-8"
    )
    return path


@pytest.fixture
def isolated_rate_limit_redis():
    with Redis.from_url(os.environ["REDIS_TEST_URL"]) as redis:
        assert int(redis.connection_pool.connection_kwargs["db"]) >= 1, "REDIS_TEST_URL must not target DB0"
        try:
            assert redis.ping()
            for key in redis.scan_iter(match="riskdesk:ratelimit:*"):
                redis.delete(key)
            yield redis
        finally:
            for key in redis.scan_iter(match="riskdesk:ratelimit:*"):
                redis.delete(key)


@pytest.fixture
def seeded_settings(database, model_file, isolated_rate_limit_redis):
    settings = Settings(
        _env_file=None,
        env="test",
        redis_url=os.environ["REDIS_TEST_URL"],
        database_url=database.url.render_as_string(hide_password=False),
        model_path=model_file,
        # Keep legacy module tests independent of an optional research release.
        # The bankruptcy runtime tests exercise its real artifact separately.
        bankruptcy_release_path=model_file.parent / "absent-bankruptcy-release",
        jwt_secret="test-signing-key-used-by-the-app-factory",
        jwt_access_token_expire_minutes=7,
    )
    tables = [
        User.__table__, ModelVersion.__table__, AuditLog.__table__,
        Company.__table__, FinancialFeature.__table__, Score.__table__,
        ScoreRevision.__table__, BankruptcyAssessment.__table__,
    ]
    try:
        Base.metadata.create_all(database, tables=tables)
        hashed = hash_password(FIXTURE_PASSWORD)
        with Session(database) as session, session.begin():
            session.add_all(
                User(email=f"{role}@example.test", full_name=f"Test {role}", role=role, hashed_password=hashed)
                for role in ("admin", "analyst", "viewer")
            )
        yield settings
    finally:
        Base.metadata.drop_all(database, tables=tables)


@pytest.fixture
def login():
    def sign_in(client, role):
        response = client.post(
            "/api/v1/auth/login", json={"email": f"{role}@example.test", "password": FIXTURE_PASSWORD},
        )
        assert response.status_code == 200, response.text
        return response.json()

    return sign_in
