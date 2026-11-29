from sqlalchemy import BigInteger, CheckConstraint, DateTime, Integer, MetaData, column
from sqlalchemy.dialects.mssql import BIT, DATETIME2
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.sql.functions import FunctionElement

TIMESTAMP = DATETIME2()
BOOLEAN = BIT()
BIGINT_ID = BigInteger()


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(column_0_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        },
    )


class utc_timestamp(FunctionElement):
    type = DateTime()
    inherit_cache = True


@compiles(utc_timestamp, "mssql")
def _mssql_utc_timestamp(element, compiler, **kwargs):
    return "SYSUTCDATETIME()"


class _json_is_valid(FunctionElement):
    type = Integer()
    inherit_cache = True


@compiles(_json_is_valid, "mssql")
def _mssql_json_is_valid(element, compiler, **kwargs):
    return f"ISJSON({compiler.process(element.clauses, **kwargs)}, VALUE)"


def json_check(column_name: str, *, nullable: bool = False) -> CheckConstraint:
    value = column(column_name)
    condition = _json_is_valid(value) == 1
    if nullable:
        condition = value.is_(None) | condition
    return CheckConstraint(condition)
