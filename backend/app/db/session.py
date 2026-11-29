from collections.abc import Iterator

from fastapi import Request
from sqlalchemy import URL, Engine, create_engine, make_url, text
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool


def sql_server_url(url: str | URL) -> URL:
    try:
        parsed = make_url(url)
    except ArgumentError:
        raise ValueError("DATABASE_URL must be a valid mssql+pyodbc URL") from None
    if parsed.drivername != "mssql+pyodbc":
        raise ValueError("DATABASE_URL must use SQL Server (mssql+pyodbc)")
    return parsed


def create_database_engine(url: str | URL, *, pooled: bool = True) -> Engine:
    parsed = sql_server_url(url)
    options = {"hide_parameters": True, "connect_args": {"timeout": 3}, "fast_executemany": True}
    if parsed.query.get("driver") == "ODBC Driver 18 for SQL Server":
        if not any(key.lower() == "longasmax" for key in parsed.query):
            parsed = parsed.update_query_dict({"LongAsMax": "Yes"})
    if pooled:
        options.update(pool_pre_ping=True, pool_size=10, pool_timeout=3)
    else:
        options["poolclass"] = NullPool
    return create_engine(parsed, **options)


def get_db_session(request: Request) -> Iterator[Session]:
    """Yield a session scoped to the request. The caller owns transaction commits."""
    with request.app.state.session_factory() as session:
        yield session


def check_database(engine: Engine) -> None:
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))


def acquire_transaction_lock(session: Session, resource: str) -> bool:
    status = session.scalar(text("""
        DECLARE @result int;
        EXEC @result = sp_getapplock @Resource = :resource,
            @LockMode = 'Exclusive', @LockOwner = 'Transaction', @LockTimeout = 10000;
        SELECT @result;
    """), {"resource": resource})
    return status is not None and status >= 0
