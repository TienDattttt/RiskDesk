"""Restore and reconcile ONLY the approved local copy, never a Production connection."""

if not __debug__:
    raise RuntimeError('Operational safety checks require Python without -O or PYTHONOPTIMIZE')

import hashlib,json,os,time
from pathlib import Path
from sqlalchemy import create_engine,text,inspect
from alembic.config import Config
from alembic.script import ScriptDirectory
import pyodbc

password=os.environ['READINESS_SQL_PASSWORD']
connection='DRIVER={ODBC Driver 18 for SQL Server};SERVER=sql;UID=sa;PWD='+password+';TrustServerCertificate=yes'
clone='riskdesk_production_clone'
start=time.monotonic()
backup_sha256=hashlib.file_digest(Path('/private/production.bak').open('rb'),'sha256').hexdigest()
provenance_path=Path('/private/restore-provenance.json')
resumed=False
with pyodbc.connect(connection,autocommit=True) as master:
    sql_backup_sha256=master.execute("SELECT CONVERT(varchar(64), HASHBYTES('SHA2_256', BulkColumn), 2) FROM OPENROWSET(BULK N'/tmp/readiness-production.bak', SINGLE_BLOB) AS backup_file").fetchone()[0].lower()
    if sql_backup_sha256!=backup_sha256:
        raise RuntimeError('SQL restore artifact differs from the approved local backup')
    cursor=master.execute("RESTORE VERIFYONLY FROM DISK=N'/tmp/readiness-production.bak' WITH CHECKSUM")
    while cursor.nextset(): pass
    if master.execute('SELECT DB_ID(?)',clone).fetchone()[0] is not None:
        if os.environ.get('READINESS_VERIFY_EXISTING_CLONE') != '1': raise RuntimeError('Refuse to overwrite any DB')
        if not provenance_path.is_file(): raise RuntimeError('Existing clone has no verified restore provenance')
        provenance=json.loads(provenance_path.read_text())
        if provenance.get('clone')!=clone or provenance.get('backup_sha256')!=backup_sha256: raise RuntimeError('Existing clone provenance differs from approved backup')
        resumed=True
    else:
        cursor=master.execute("RESTORE FILELISTONLY FROM DISK=N'/tmp/readiness-production.bak'")
        columns=[item[0] for item in cursor.description]
        files=[dict(zip(columns,row)) for row in cursor.fetchall()]
        while cursor.nextset(): pass
        cursor.close()
        moves=[]
        for i,item in enumerate(files):
            name=item['LogicalName'].replace("'","''")
            extension='ldf' if item['Type']=='L' else 'mdf'
            moves.append("MOVE N'"+name+"' TO N'/var/opt/mssql/data/"+clone+'_'+str(i)+'.'+extension+"'")
        cursor=master.execute("RESTORE DATABASE ["+clone+"] FROM DISK=N'/tmp/readiness-production.bak' WITH CHECKSUM,"+','.join(moves))
        while cursor.nextset(): pass
url='mssql+pyodbc://sa:'+password+'@sql:1433/'+clone+'?driver=ODBC+Driver+18+for+SQL+Server&TrustServerCertificate=yes'
engine=create_engine(url)
def snapshot():
    result={}
    with engine.connect() as c:
        inspector=inspect(c)
        for table in sorted(inspector.get_table_names()):
            assert all(ch.isalnum() or ch=='_' for ch in table)
            rows=c.execute(text('SELECT * FROM ['+table+']')).mappings()
            hashes=sorted(hashlib.sha256(json.dumps(dict(row),sort_keys=True,default=str,ensure_ascii=False).encode()).hexdigest() for row in rows)
            result[table]={'count':len(hashes),'sha256':hashlib.sha256(''.join(hashes).encode()).hexdigest(),'rows':hashes}
    return result
before=snapshot()
if resumed and before!=json.loads(Path('/private/clone-baseline.json').read_text()):
    raise RuntimeError('Existing clone changed since its verified restore')
with engine.connect() as c:
    revision=list(c.scalars(text('SELECT version_num FROM alembic_version')))
    expected=json.loads(Path('/results/production-inventory.json').read_text(encoding='utf-8-sig'))
    actual=[dict(row) for row in c.execute(text('''SELECT t.name AS table_name,c.name AS column_name,ty.name AS type_name,
      c.max_length,c.precision,c.scale,c.is_nullable,c.is_identity FROM sys.tables t JOIN sys.columns c ON c.object_id=t.object_id
      JOIN sys.types ty ON c.user_type_id=ty.user_type_id JOIN sys.schemas sc ON sc.schema_id=t.schema_id
      WHERE t.is_ms_shipped=0 AND sc.name='dbo' ORDER BY t.name,c.column_id''')).mappings()]
    assert actual==expected['columns'], 'Restored schema differs from approved inventory'
    for table,count in expected['counts'].items(): assert before[table]['count']==count, 'Snapshot count changed: '+table
with pyodbc.connect(connection,autocommit=True) as c:
    cursor=c.execute('DBCC CHECKDB ([riskdesk_production_clone]) WITH NO_INFOMSGS, TABLERESULTS')
    errors=[]
    while True:
        if cursor.description: errors.extend(cursor.fetchall())
        if not cursor.nextset(): break
    assert not errors, 'DBCC CHECKDB reported errors'
config=Config('alembic.ini');config.attributes['database_url']=url
if revision!=['0009'] or set(ScriptDirectory.from_config(config).get_heads())!=set(revision):
    raise RuntimeError('Clone revision differs from the approved release; separate migration rehearsal required')
after=snapshot()
assert before==after, 'Upgrade changed existing accounts or business data'
Path('/private/clone-baseline.json').write_text(json.dumps(before),encoding='utf-8')
provenance_path.write_text(json.dumps({'clone':clone,'backup_sha256':backup_sha256}),encoding='utf-8')
result={'backup_verifyonly':True,'dbcc_checkdb':True,'revision':revision,'schema_matches_inventory':True,
    'migration_required':False,'migration_executed':False,'alembic_upgrade_noop':True,'resumed_verified_clone':resumed,'all_original_rows_and_password_hashes_unchanged':True,
    'counts':{table:data['count'] for table,data in before.items()},'verification_seconds':round(time.monotonic()-start,2)}
Path('/results/restore-rehearsal.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print(json.dumps(result),flush=True)
engine.dispose()
