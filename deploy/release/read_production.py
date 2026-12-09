"""Approved read-only Production inventory: metadata/counts, never row contents."""

if not __debug__:
    raise RuntimeError('Operational safety checks require Python without -O or PYTHONOPTIMIZE')

import json
from sqlalchemy import text
from app.core.config import get_settings
from app.db.session import create_database_engine
s=get_settings()
assert s.env=='production', 'Expected Production; do not inspect another environment'
engine=create_database_engine(s.database_url)
result={'environment':s.env,'smtp':{'configured':s.smtp_configured,'host':s.smtp_host,
    'port':s.smtp_port,'tls':s.smtp_use_tls,'ssl':s.smtp_use_ssl,
    'credential_present':bool(s.smtp_password and s.smtp_password.get_secret_value()),
    'credential_file_configured':bool(getattr(s,'smtp_password_file',None))}}
with engine.connect() as c:
    result['database']=c.scalar(text('SELECT DB_NAME()'))
    result['sql_version']=c.scalar(text("SELECT CONVERT(varchar(32),SERVERPROPERTY('ProductVersion'))"))
    result['revision']=list(c.scalars(text('SELECT version_num FROM alembic_version')))
    columns=c.execute(text('''SELECT t.name AS table_name,c.name AS column_name,ty.name AS type_name,
      c.max_length,c.precision,c.scale,c.is_nullable,c.is_identity
      FROM sys.tables t JOIN sys.columns c ON c.object_id=t.object_id
      JOIN sys.types ty ON c.user_type_id=ty.user_type_id
      JOIN sys.schemas sc ON sc.schema_id=t.schema_id
      WHERE t.is_ms_shipped=0 AND sc.name='dbo' ORDER BY t.name,c.column_id''')).mappings()
    result['columns']=[dict(row) for row in columns]
    names=sorted({row['table_name'] for row in result['columns']})
    result['counts']={}
    for name in names:
        assert all(ch.isalnum() or ch=='_' for ch in name)
        result['counts'][name]=c.scalar(text('SELECT COUNT_BIG(*) FROM dbo.['+name+']'))
    result['foreign_keys']=[dict(row) for row in c.execute(text('''SELECT fk.name,OBJECT_NAME(fk.parent_object_id) AS parent_table,
      OBJECT_NAME(fk.referenced_object_id) AS referenced_table,fk.is_disabled,fk.is_not_trusted
      FROM sys.foreign_keys fk ORDER BY fk.name''')).mappings()]
engine.dispose()
print(json.dumps(result,default=str))
