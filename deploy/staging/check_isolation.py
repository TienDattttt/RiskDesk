"""Run before serving traffic, using only the new staging application credentials."""

if not __debug__:
    raise RuntimeError('Operational safety checks require Python without -O or PYTHONOPTIMIZE')

import json
import os
import socket

from redis import Redis
from sqlalchemy import make_url, text
from app.core.config import Settings
from app.db.session import create_database_engine

settings = Settings()
url = make_url(settings.database_url)
assert settings.env == 'staging'
assert url.database == 'riskdesk_pwa_stage_20261208'
assert url.username == 'riskdesk_pwa_app_20261208'
assert url.host == 'sql-gateway'
assert settings.redis_url.startswith('redis://:') and '@redis:6379/0' in settings.redis_url
assert settings.smtp_host == 'smtp' and not settings.smtp_use_tls
engine = create_database_engine(settings.database_url)
with engine.connect() as connection:
    row = connection.execute(text("SELECT DB_NAME(), ORIGINAL_LOGIN(), IS_SRVROLEMEMBER('sysadmin'), IS_MEMBER('db_owner'), IS_MEMBER('db_datareader'), IS_MEMBER('db_datawriter'), HAS_PERMS_BY_NAME(DB_NAME(),'DATABASE','CREATE TABLE')")).one()
    assert tuple(row) == (url.database, url.username, 0, 0, 1, 1, 0), 'Staging SQL privilege mismatch'
    names = connection.scalars(text('SELECT name FROM sys.databases WHERE database_id > 4 AND name <> :own'), {'own': url.database}).all()
    for name in names:
        assert connection.scalar(text('SELECT HAS_DBACCESS(:name)'), {'name': name}) in (0, None), 'Production database is accessible'
    limits = connection.execute(text('SELECT type, max_size FROM sys.database_files')).all()
    assert all(0 < maximum <= (65536 if kind == 0 else 32768) for kind, maximum in limits), 'Unbounded staging SQL file'
engine.dispose()
assert Redis.from_url(settings.redis_url).ping()
for host, port in [(os.environ['PRODUCTION_REDIS_IP'], 6379), (os.environ['PRODUCTION_API_IP'], 8000), (os.environ['PRODUCTION_SQL_IP'], 1433)]:
    try:
        peer = socket.create_connection((host, port), timeout=2)
    except OSError:
        pass
    else:
        peer.close()
        raise AssertionError('Direct production private-network access is possible')
print(json.dumps({'isolation': 'passed', 'database': url.database, 'sql_login': url.username, 'production_db_access': False, 'ddl_or_sysadmin': False, 'direct_production_network': False, 'redis': 'separate', 'smtp': 'private_capture'}))
