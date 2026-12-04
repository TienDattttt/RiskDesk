from alembic import context
from sqlalchemy import Connection

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.base import Base
from app.db.session import create_database_engine, sql_server_url
from app.modules.alerts import models as alert_models  # noqa: F401
from app.modules.audit import models as audit_models  # noqa: F401
from app.modules.bankruptcy import models as bankruptcy_models  # noqa: F401
from app.modules.companies import models as company_models  # noqa: F401
from app.modules.model_versions import models as model_version_models  # noqa: F401
from app.modules.reporting import models as report_models  # noqa: F401
from app.modules.scores import models as score_models  # noqa: F401
from app.modules.screening import models as screening_models  # noqa: F401
from app.modules.users import models as user_models  # noqa: F401
from app.modules.watchlist import models as watchlist_models  # noqa: F401

settings = get_settings()
configure_logging(settings.log_level)

target_metadata = Base.metadata
database_url = context.config.attributes.get("database_url", settings.database_url)


def run_migrations_offline() -> None:
    if not context.get_head_revisions():
        # With no revisions, Alembic can emit a DROP for a version table it never created.
        return
    context.configure(
        url=sql_server_url(database_url),
        target_metadata=target_metadata,
        literal_binds=True,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def migrate_connection(connection: Connection) -> None:
    sql_server_url(connection.engine.url)
    context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    if (connection := context.config.attributes.get("connection")) is not None:
        migrate_connection(connection)
        return

    engine = create_database_engine(database_url, pooled=False)
    try:
        with engine.connect() as connection:
            migrate_connection(connection)
    finally:
        engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
