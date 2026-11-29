"""Provision the local Compose database before running migrations."""

from sqlalchemy import URL, text
from sqlalchemy.exc import DBAPIError

from app.core.config import get_settings
from app.db.session import create_database_engine, sql_server_url


def ensure_database(database_url: str | URL) -> None:
    url = sql_server_url(database_url)
    if not url.database:
        raise ValueError("Database bootstrap requires a SQL Server database name")

    engine = create_database_engine(url.set(database="master"), pooled=False)
    database_exists = text("SELECT DB_ID(:name)")
    params = {"name": url.database}
    database_name = engine.dialect.identifier_preparer.quote_identifier(url.database)
    try:
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
            if connection.scalar(database_exists, params) is not None:
                return
            try:
                connection.exec_driver_sql(f"CREATE DATABASE {database_name}")
            except DBAPIError:
                # A concurrent bootstrap can create the database after our existence check.
                if connection.scalar(database_exists, params) is None:
                    raise
    finally:
        engine.dispose()


def main() -> None:
    ensure_database(get_settings().database_url)


if __name__ == "__main__":
    main()
