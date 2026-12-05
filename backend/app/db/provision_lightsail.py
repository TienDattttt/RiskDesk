"""Provision SQL Server Express database and least-privilege logins for Lightsail."""

import os
import re

from sqlalchemy import URL

from app.db.bootstrap import ensure_database
from app.db.session import create_database_engine, sql_server_url

_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
_MIN_PASSWORD_LEN = 12


def validate_identifier(name: str) -> str:
    if not isinstance(name, str) or not _IDENTIFIER_RE.fullmatch(name):
        raise ValueError(f"Invalid SQL Server identifier: {name!r}")
    return name


def quote_tsql_literal(value: str) -> str:
    if not isinstance(value, str) or "\x00" in value:
        raise ValueError("Invalid SQL string literal")
    return "N'" + value.replace("'", "''") + "'"


def _validate_password(password: str, label: str) -> str:
    if not isinstance(password, str) or "\x00" in password or len(password.strip()) < _MIN_PASSWORD_LEN:
        raise ValueError(f"{label} must be at least {_MIN_PASSWORD_LEN} characters long")
    return password


def build_principal_statements(
    database_name: str,
    migrator_login: str,
    migrator_password: str,
    app_login: str,
    app_password: str,
) -> tuple[list[str], list[str]]:
    db = validate_identifier(database_name)
    migrator = validate_identifier(migrator_login)
    app_user = validate_identifier(app_login)
    if migrator.lower() == app_user.lower():
        raise ValueError("Migration login and application login must be distinct")

    migrator_pw = _validate_password(migrator_password, "DB_MIGRATION_PASSWORD")
    app_pw = _validate_password(app_password, "DB_APP_PASSWORD")
    if migrator_pw == app_pw:
        raise ValueError("Migration password and application password must be distinct")

    master_statements: list[str] = []
    for login, password in ((migrator, migrator_pw), (app_user, app_pw)):
        login_literal = quote_tsql_literal(login)
        password_literal = quote_tsql_literal(password)
        master_statements.append(
            f"IF NOT EXISTS (SELECT 1 FROM sys.server_principals WHERE name = {login_literal}) "
            f"CREATE LOGIN [{login}] WITH PASSWORD = {password_literal}, "
            f"DEFAULT_DATABASE = [{db}], CHECK_POLICY = ON, CHECK_EXPIRATION = OFF; "
            f"ELSE "
            f"ALTER LOGIN [{login}] WITH PASSWORD = {password_literal}, "
            f"DEFAULT_DATABASE = [{db}], CHECK_POLICY = ON, CHECK_EXPIRATION = OFF;"
        )

    migrator_literal = quote_tsql_literal(migrator)
    app_literal = quote_tsql_literal(app_user)
    db_statements = [
        f"IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = {migrator_literal}) "
        f"CREATE USER [{migrator}] FOR LOGIN [{migrator}]; "
        f"ELSE "
        f"ALTER USER [{migrator}] WITH LOGIN = [{migrator}];",
        f"ALTER ROLE [db_owner] ADD MEMBER [{migrator}];",
        f"IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = {app_literal}) "
        f"CREATE USER [{app_user}] FOR LOGIN [{app_user}]; "
        f"ELSE "
        f"ALTER USER [{app_user}] WITH LOGIN = [{app_user}];",
        f"ALTER ROLE [db_datareader] ADD MEMBER [{app_user}];",
        f"ALTER ROLE [db_datawriter] ADD MEMBER [{app_user}];",
    ]
    return master_statements, db_statements


def provision_principals(
    sa_url: str | URL,
    *,
    migrator_login: str,
    migrator_password: str,
    app_login: str,
    app_password: str,
) -> None:
    parsed = sql_server_url(sa_url)
    if not parsed.database:
        raise ValueError("Database provisioning requires a SQL Server database name")

    master_statements, db_statements = build_principal_statements(
        parsed.database,
        migrator_login,
        migrator_password,
        app_login,
        app_password,
    )
    ensure_database(parsed)

    master_engine = create_database_engine(parsed.set(database="master"), pooled=False)
    try:
        with master_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
            for statement in master_statements:
                connection.exec_driver_sql(statement)
    finally:
        master_engine.dispose()

    db_engine = create_database_engine(parsed, pooled=False)
    try:
        with db_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
            for statement in db_statements:
                connection.exec_driver_sql(statement)
    finally:
        db_engine.dispose()


def main() -> None:
    sa_password = os.environ.get("MSSQL_SA_PASSWORD", "")
    migrator_password = os.environ.get("DB_MIGRATION_PASSWORD", "")
    app_password = os.environ.get("DB_APP_PASSWORD", "")
    if not sa_password.strip():
        raise ValueError("MSSQL_SA_PASSWORD is required to provision Lightsail SQL Server")

    database_name = validate_identifier(os.environ.get("DATABASE_NAME", "fin_distress"))
    host = os.environ.get("MSSQL_HOST", "mssql").strip() or "mssql"
    port = int(os.environ.get("MSSQL_PORT", "1433"))
    migrator_login = os.environ.get("DB_MIGRATION_USER", "riskdesk_migrator")
    app_login = os.environ.get("DB_APP_USER", "riskdesk_app")

    sa_url = URL.create(
        "mssql+pyodbc",
        username="sa",
        password=sa_password,
        host=host,
        port=port,
        database=database_name,
        query={
            "driver": "ODBC Driver 18 for SQL Server",
            "Encrypt": "yes",
            "TrustServerCertificate": "yes",
        },
    )
    provision_principals(
        sa_url,
        migrator_login=migrator_login,
        migrator_password=migrator_password,
        app_login=app_login,
        app_password=app_password,
    )


if __name__ == "__main__":
    main()
