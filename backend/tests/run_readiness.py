"""Wait for an isolated SQL, then run the accepted regression unchanged."""
import os,time,subprocess,sys
from pathlib import Path
import pyodbc
password=os.environ['READINESS_SQL_PASSWORD']
url='mssql+pyodbc://sa:'+password+'@sql:1433/riskdesk_readiness_test?driver=ODBC+Driver+18+for+SQL+Server&TrustServerCertificate=yes'
for attempt in range(120):
    try:
        with pyodbc.connect('DRIVER={ODBC Driver 18 for SQL Server};SERVER=sql;UID=sa;PWD='+password+';TrustServerCertificate=yes',timeout=2,autocommit=True) as con:
            con.execute("IF DB_ID('riskdesk_readiness_test') IS NULL CREATE DATABASE riskdesk_readiness_test")
            print('Isolated SQL ready: '+str(con.execute('SELECT SERVERPROPERTY(\'ProductVersion\')').fetchone()[0]),flush=True)
        break
    except pyodbc.Error:
        if attempt%12==0: print('Waiting for fresh isolated SQL initialization',flush=True)
        time.sleep(5)
else: sys.exit('Isolated SQL initialization timeout')
os.environ['MSSQL_TEST_DATABASE_URL']=url
sys.exit(subprocess.call([sys.executable,'-m','pytest',str(Path(__file__).resolve().parent),'-q','-p','no:cacheprovider','--junitxml=/results/backend.xml'], cwd=Path(__file__).resolve().parents[2]))
