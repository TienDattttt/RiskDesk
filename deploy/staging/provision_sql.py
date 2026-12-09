"""Create-only staging principals and bounded database; never ALTER an existing login."""

if not __debug__:
    raise RuntimeError('Operational safety checks require Python without -O or PYTHONOPTIMIZE')

import os
from sqlalchemy import URL, text
from app.db.session import create_database_engine
from app.db.provision_lightsail import quote_tsql_literal

DB = 'riskdesk_pwa_stage_20261208'
APP = 'riskdesk_pwa_app_20261208'
MIGRATOR = 'riskdesk_pwa_migrator_20261208'
assert os.environ['DATABASE_NAME'] == DB
assert os.environ['DB_APP_USER'] == APP and os.environ['DB_MIGRATION_USER'] == MIGRATOR
passwords = [os.environ[name] for name in ['MSSQL_SA_PASSWORD', 'DB_APP_PASSWORD', 'DB_MIGRATION_PASSWORD']]
assert len(set(passwords)) == 3 and min(map(len, passwords)) >= 12
url = URL.create('mssql+pyodbc', username='sa', password=passwords[0], host='sql-gateway', port=1433,
                 database='master', query={'driver': 'ODBC Driver 18 for SQL Server', 'Encrypt': 'yes', 'TrustServerCertificate': 'yes'})
engine = create_database_engine(url, pooled=False)
try:
    with engine.connect().execution_options(isolation_level='AUTOCOMMIT') as connection:
        exists = connection.scalar(text('SELECT DB_ID(:db)'), {'db': DB})
        principals = connection.scalar(text('SELECT COUNT(*) FROM sys.server_principals WHERE name IN (:app,:migrator)'), {'app': APP, 'migrator': MIGRATOR})
        assert exists is None and principals == 0, 'Refuse existing staging namespace; no account has been modified'
        connection.exec_driver_sql(
            f"CREATE DATABASE [{DB}] ON PRIMARY (NAME=N'{DB}', FILENAME=N'/var/opt/mssql/data/{DB}.mdf', SIZE=128MB, MAXSIZE=512MB, FILEGROWTH=16MB) "
            f"LOG ON (NAME=N'{DB}_log', FILENAME=N'/var/opt/mssql/data/{DB}_log.ldf', SIZE=64MB, MAXSIZE=256MB, FILEGROWTH=16MB)"
        )
        for name, password in [(APP, passwords[1]), (MIGRATOR, passwords[2])]:
            connection.exec_driver_sql(f"CREATE LOGIN [{name}] WITH PASSWORD={quote_tsql_literal(password)}, DEFAULT_DATABASE=[{DB}], CHECK_POLICY=ON, CHECK_EXPIRATION=OFF")
    with engine.connect().execution_options(isolation_level='AUTOCOMMIT') as connection:
        connection.exec_driver_sql(f'USE [{DB}]')
        connection.exec_driver_sql(f'CREATE USER [{APP}] FOR LOGIN [{APP}]')
        connection.exec_driver_sql(f'ALTER ROLE [db_datareader] ADD MEMBER [{APP}]')
        connection.exec_driver_sql(f'ALTER ROLE [db_datawriter] ADD MEMBER [{APP}]')
        connection.exec_driver_sql(f'CREATE USER [{MIGRATOR}] FOR LOGIN [{MIGRATOR}]')
        connection.exec_driver_sql(f'ALTER ROLE [db_owner] ADD MEMBER [{MIGRATOR}]')
        connection.exec_driver_sql('ALTER DATABASE SCOPED CONFIGURATION SET MAXDOP = 1')
        connection.exec_driver_sql(f'ALTER DATABASE [{DB}] SET RECOVERY SIMPLE')
finally:
    engine.dispose()
print('New bounded staging database and create-only principals provisioned.')
