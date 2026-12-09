"""Prepare only a new staging project. Run from its separate checkout on the existing host.

Production containers, configuration files, image tags and existing database principals
are never mutated. A new database/login shares the SQL engine, not application data.
"""

if not __debug__:
    raise RuntimeError('Operational safety checks require Python without -O or PYTHONOPTIMIZE')

import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[2]
HERE = ROOT / 'deploy/staging'
assert ROOT == Path('/home/ubuntu/riskdesk-staging-20261208'), 'Refuse an unexpected destination'
PROJECT = 'riskdesk-pwa-stage'
DATABASE = 'riskdesk_pwa_stage_20261208'
APP_USER = 'riskdesk_pwa_app_20261208'
MIGRATOR = 'riskdesk_pwa_migrator_20261208'
IMAGE = 'riskdesk-pwa-backend:a634e03'


def run(args, *, quiet=False, confidential=False, **kwargs):
    result = subprocess.run(args, text=True, capture_output=True, **kwargs)
    if result.returncode:
        log = HERE / '.last-staging-error'
        log.write_text('Credential-bearing provisioning output suppressed.' if confidential else result.stdout + result.stderr)
        log.chmod(0o600)
        raise RuntimeError('Staging command failed; private diagnostic: ' + str(log))
    return result.stdout.strip()


def inspect(name):
    return json.loads(run(['docker', 'inspect', name]))[0]


def fingerprint(obj):
    return {'id': obj['Id'], 'started': obj['State']['StartedAt'], 'image': obj['Image'],
            'config': hashlib.sha256(json.dumps(obj['Config'], sort_keys=True).encode()).hexdigest(),
            'mounts': hashlib.sha256(json.dumps(obj['Mounts'], sort_keys=True).encode()).hexdigest()}


def private_file(path, content):
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, 'w') as target:
        target.write(content)
    path.chmod(0o600)


def env_text(values):
    # Values are generated URL-safe secrets, JSON or fixed strings without newlines.
    assert all('\n' not in str(value) for value in values.values())
    return ''.join(key + '=' + str(value) + '\n' for key, value in values.items())


def compose(*args):
    return run(['docker', 'compose', '--env-file', '.env.stage', '-f', 'compose.yaml', '-p', PROJECT, *args], cwd=HERE)


def main():
    names = ['riskdesk-prod-' + service + '-1' for service in ['api', 'worker', 'beat', 'mssql', 'redis', 'caddy']]
    baseline = {name: fingerprint(inspect(name)) for name in names}
    state_path = HERE / '.baseline-production.json'
    if state_path.exists():
        assert json.loads(state_path.read_text()) == baseline, 'Production baseline changed; re-audit before continuing'
    else:
        private_file(state_path, json.dumps(baseline))
    sql = inspect('riskdesk-prod-mssql-1')
    sql_env = dict(item.split('=', 1) for item in sql['Config']['Env'])
    prod_net = 'riskdesk-prod_riskdesk-internal'
    api_ip = inspect('riskdesk-prod-api-1')['NetworkSettings']['Networks'][prod_net]['IPAddress']
    redis_ip = inspect('riskdesk-prod-redis-1')['NetworkSettings']['Networks'][prod_net]['IPAddress']
    sql_ip = sql['NetworkSettings']['Networks'][prod_net]['IPAddress']
    env_path = HERE / '.env.stage'
    if not env_path.exists():
        # Refuse collisions rather than reset any existing account or database.
        query = "SET NOCOUNT ON; IF DB_ID('" + DATABASE + "') IS NOT NULL OR EXISTS (SELECT 1 FROM sys.server_principals WHERE name IN ('" + APP_USER + "','" + MIGRATOR + "')) THROW 51000,'Staging namespace collision',1;"
        run(['docker', 'exec', 'riskdesk-prod-mssql-1', 'sh', '-ec', 'SQLCMDPASSWORD="$MSSQL_SA_PASSWORD" /opt/mssql-tools18/bin/sqlcmd -S localhost -U sa -C -b -Q "$1"', 'sqlcmd', query])
        app_password = secrets.token_urlsafe(32)
        migrator_password = secrets.token_urlsafe(32)
        redis_password = secrets.token_urlsafe(32)
        redis_image = json.loads(run(['docker', 'image', 'inspect', inspect('riskdesk-prod-redis-1')['Image']]))[0]['RepoDigests'][0]
        tunnel_image = json.loads(run(['docker', 'image', 'inspect', 'cloudflare/cloudflared:latest']))[0]['RepoDigests'][0]
        def database_url(user, password):
            return 'mssql+pyodbc://' + user + ':' + quote(password, safe='') + '@sql-gateway:1433/' + DATABASE + '?driver=ODBC+Driver+18+for+SQL+Server&Encrypt=yes&TrustServerCertificate=yes'
        env = {
            'STAGING_IMAGE': IMAGE, 'REDIS_IMAGE': redis_image, 'TUNNEL_IMAGE': tunnel_image,
            'STAGING_REDIS_PASSWORD': redis_password, 'ENV': 'staging', 'ENABLE_API_DOCS': 'false',
            'ENABLE_SELF_REGISTRATION': 'true', 'PYTHONPATH': '/app',
            'DATABASE_URL': database_url(APP_USER, app_password),
            'REDIS_URL': 'redis://:' + redis_password + '@redis:6379/0',
            'JWT_SECRET': secrets.token_hex(48), 'CORS_ORIGINS': '[]', 'TRUSTED_PROXIES': '[]',
            'MODEL_PATH': '/app/release/runtime/financial_distress_model.joblib',
            'BANKRUPTCY_RELEASE_PATH': '/app/release/bankruptcy', 'MODEL_ARTIFACTS_DIR': '/model-artifacts',
            'REPORTS_STORAGE_PATH': '/app/storage/reports', 'APP_PUBLIC_URL': '',
            'SMTP_HOST': 'smtp', 'SMTP_PORT': '1025', 'SMTP_FROM_EMAIL': 'riskdesk-staging@example.test',
            'SMTP_USE_TLS': 'false', 'SMTP_USE_SSL': 'false', 'OPENBLAS_NUM_THREADS': '1', 'OMP_NUM_THREADS': '1',
        }
        private_file(env_path, env_text(env))
        private_file(HERE / '.env.migrate', env_text({**env, 'DATABASE_URL': database_url(MIGRATOR, migrator_password)}))
    compose('config', '--quiet')
    compose('up', '-d', 'sql-gateway', 'redis', 'smtp')
    common = ['docker', 'run', '--rm', '--network', PROJECT + '-private']
    # A newly started gateway may not be listening when compose returns.
    run([*common, IMAGE, 'python', '-c',
         "import socket,time\nfor attempt in range(30):\n try:\n  socket.create_connection(('sql-gateway',1433),2).close(); break\n except OSError:\n  time.sleep(1)\nelse:\n raise RuntimeError('Staging SQL gateway is not ready')"])
    complete = HERE / '.provision-complete'
    if not complete.exists():
        # Production SA exists only in memory and in an ephemeral --rm container, never a staging file.
        current_env = dict(line.split('=', 1) for line in env_path.read_text().splitlines())
        migrate_env = dict(line.split('=', 1) for line in (HERE / '.env.migrate').read_text().splitlines())
        from urllib.parse import urlsplit, unquote
        provision = {**current_env, 'MSSQL_SA_PASSWORD': sql_env['MSSQL_SA_PASSWORD'], 'DATABASE_NAME': DATABASE,
                     'MSSQL_HOST': 'sql-gateway', 'DB_MIGRATION_USER': MIGRATOR,
                     'DB_MIGRATION_PASSWORD': unquote(urlsplit(migrate_env['DATABASE_URL']).password),
                     'DB_APP_USER': APP_USER, 'DB_APP_PASSWORD': unquote(urlsplit(current_env['DATABASE_URL']).password)}
        run([*common, '--env-file', '/dev/stdin', IMAGE, 'python', '/app/staging/provision_sql.py'], input=env_text(provision), confidential=True)
        private_file(complete, DATABASE + '\n' + APP_USER + '\n' + MIGRATOR)
    run([*common, '--env-file', str(HERE / '.env.migrate'), IMAGE, 'alembic', 'upgrade', 'head'])
    isolation = run([*common, '--env-file', str(env_path), '-e', 'PRODUCTION_API_IP=' + api_ip,
                     '-e', 'PRODUCTION_REDIS_IP=' + redis_ip, '-e', 'PRODUCTION_SQL_IP=' + sql_ip,
                     IMAGE, 'python', '/app/staging/check_isolation.py'])
    assert {name: fingerprint(inspect(name)) for name in names} == baseline, 'Production containers changed'
    private_file(HERE / '.isolation-passed.json', isolation)
    print(isolation)
    print('Staging prerequisites ready. Production containers/configuration unchanged. API not yet published.')


if __name__ == '__main__':
    main()
