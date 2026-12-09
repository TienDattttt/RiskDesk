param([switch]$BackendRegression, [switch]$BrowserE2E, [switch]$HostResearch, [switch]$SkipBuild)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$project = 'riskdesk-e2e-' + [guid]::NewGuid().ToString('N').Substring(0, 10)
$password = 'E2e9-' + [guid]::NewGuid().ToString('N')
$url = 'mssql+pyodbc://sa:{0}@mssql:1433/fin_distress_e2e?driver=ODBC+Driver+18+for+SQL+Server&TrustServerCertificate=yes' -f $password
$variables = @{
    LOCAL_APP_ENV = 'test'
    LOCAL_DATABASE_NAME = 'fin_distress_e2e'
    MSSQL_SA_PASSWORD = $password
    MSSQL_MEMORY_LIMIT_MB = '1024'
    DATABASE_URL = $url
    MIGRATION_DATABASE_URL = $url
    REDIS_URL = 'redis://redis:6379/0'
    JWT_SECRET = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
    CORS_ORIGINS = '["http://localhost:3000"]'
    BANKRUPTCY_TEST_EMAIL = 'bankruptcy-' + [guid]::NewGuid().ToString('N') + '@example.test'
    BANKRUPTCY_TEST_PASSWORD = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
    BANKRUPTCY_TEST_BASE_URL = ''
    PYTHONPATH = ''
    PLAYWRIGHT_BASE_URL = ''
    PLAYWRIGHT_EMAIL = ''
    PLAYWRIGHT_PASSWORD = ''
    MAIL_CAPTURE_ROOT = ''
    RISKDESK_MAIL_CAPTURE_CONTAINER = ''
    RISKDESK_STAGING_SSH_KEY = ''
    SMTP_USERNAME = ''
    SMTP_PASSWORD = ''
}
$previous = @{}
$envFile = New-TemporaryFile
$compose = @('compose', '--project-directory', $root, '--env-file', $envFile.FullName, '-p', $project,
    '--profile', 'mlflow', '-f', (Join-Path $root 'compose.yaml'),
    '-f', (Join-Path $root 'compose.override.yaml'), '-f', (Join-Path $PSScriptRoot 'docker-compose.real-data.yml'))

function Invoke-E2eDocker {
    param([Parameter(Mandatory)][string[]]$Arguments)
    & docker @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Docker $($Arguments[0]) exited with code $LASTEXITCODE." }
}

try {
    foreach ($name in $variables.Keys) {
        $previous[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
        [Environment]::SetEnvironmentVariable($name, $variables[$name], 'Process')
    }
    # Build the runtime before Compose resolves the test runner's image.
    if (-not $SkipBuild) {
        Invoke-E2eDocker ($compose + @('build', 'api', 'web', 'mlflow', 'runner'))
    }
    Invoke-E2eDocker ($compose + @('up', '--no-build', '--wait', '--wait-timeout', '900'))
    $second = Invoke-E2eDocker ($compose + @('run', '--rm', '--no-deps', '-T', 'release-init'))
    $result = ($second | ConvertFrom-Json)
    $counts = $result.inserted_or_enriched
    if (($counts.companies + $counts.financial_features + $counts.enriched_features + $counts.scores) -ne 0 -or
        $result.stage -ne 'production') {
        throw "Reinstall changed the release: $second"
    }
    Write-Output "Repeat import: $second"

    $runner = Invoke-E2eDocker ($compose + @('ps', '-q', 'runner'))
    Invoke-E2eDocker @('exec', $runner, 'python', '-c',
        'import os, pyarrow, pytest, httpx, testcontainers, pypdf; assert os.getuid() != 0; assert os.environ.get(''PIP_NO_INDEX'') == ''1''')
    Invoke-E2eDocker @('exec', $runner, 'python', '/workspace/backend/tests/smtp_capture_smoke.py')
    Invoke-E2eDocker @('exec', $runner, 'python', '/workspace/backend/tests/real_data_e2e.py')
    # Provision only in this disposable stack. Credentials live in process env;
    # unittest exercises real HTTP auth and checks the persisted SQL audit row.
    $bankruptcy = @'
import os
import subprocess
import sys
from app.core.config import get_settings
from app.db.create_admin import create_admin
from app.db.session import create_database_engine
from app.modules.auth.schemas import RegistrationRequest

env = os.environ.copy()
env['BANKRUPTCY_TEST_BASE_URL'] = 'http://api:8000'
engine = create_database_engine(get_settings().database_url, pooled=False)
try:
    create_admin(engine, RegistrationRequest(email=env['BANKRUPTCY_TEST_EMAIL'],
        full_name='Bankruptcy gate operator', password=env['BANKRUPTCY_TEST_PASSWORD']))
finally:
    engine.dispose()
result = subprocess.run([sys.executable, '-m', 'unittest', 'discover', '-s',
    '/workspace/research/bankruptcy/tests', '-v'], env=env,
    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
print(result.stdout, end='')
if result.returncode != 0:
    sys.exit(result.returncode)
if 'skipped=' in result.stdout:
    sys.exit('Bankruptcy unittest gate rejected skipped tests')
'@
    Invoke-E2eDocker @('exec', '-e', 'BANKRUPTCY_TEST_EMAIL', '-e', 'BANKRUPTCY_TEST_PASSWORD',
        $runner, 'python', '-c', $bankruptcy)

    if ($HostResearch) {
        $localPython = if ($IsWindows) { Join-Path $root 'backend/.venv/Scripts/python.exe' }
                       else { Join-Path $root 'backend/.venv/bin/python' }
        $webAddress = Invoke-E2eDocker ($compose + @('port', 'web', '8080'))
        $env:BANKRUPTCY_TEST_BASE_URL = 'http://' + ($webAddress | Select-Object -Last 1).Trim()
        $env:PYTHONPATH = Join-Path $root 'backend'
        Push-Location $root
        try {
            $hostOutput = & $localPython -m unittest discover -s research/bankruptcy/tests -v 2>&1
            $hostExit = $LASTEXITCODE
            $hostOutput | Write-Output
            if ($hostExit -ne 0 -or ($hostOutput -join "`n") -match 'skipped=') {
                throw "Host bankruptcy unittest gate failed (exit $hostExit)."
            }
        }
        finally { Pop-Location }
    }

    if ($BackendRegression) {
        $regression = @'
export MSSQL_TEST_DATABASE_URL=$(python -c "from app.core.config import get_settings; from sqlalchemy import make_url; from app.db.bootstrap import ensure_database; url=make_url(get_settings().database_url).set(database='fin_distress_regression'); ensure_database(url); print(url.render_as_string(hide_password=False))")
export REDIS_TEST_URL=redis://redis:6379/1
unset MODEL_ARTIFACTS_DIR
python -m pytest -p no:cacheprovider /workspace/backend/tests -ra --tb=short --junitxml=/tmp/regressions.xml
python -c "from xml.etree import ElementTree; tree=ElementTree.parse('/tmp/regressions.xml'); assert not tree.findall('.//skipped'), 'Regression suite skipped tests'"
'@
        try {
            ($regression -replace "`r`n", "`n") | & docker exec -i $runner sh -e
            if ($LASTEXITCODE -ne 0) { throw "Docker exec exited with code $LASTEXITCODE." }
        }
        finally {
            $evidence = Join-Path $root 'artifacts/phase0'
            New-Item -ItemType Directory -Force $evidence | Out-Null
            Invoke-E2eDocker @('cp', "${runner}:/tmp/regressions.xml", (Join-Path $evidence 'backend-regressions.xml'))
        }
    }

    if ($BrowserE2E) {
        $captureRunner = ($runner | Select-Object -Last 1).Trim()
        if ($captureRunner -notmatch '^[a-f0-9]{12,64}$') {
            throw 'Disposable runner container ID is invalid.'
        }
        $env:MAIL_CAPTURE_ROOT = '/tmp/riskdesk-mail'
        $env:RISKDESK_MAIL_CAPTURE_CONTAINER = $captureRunner
        $address = Invoke-E2eDocker ($compose + @('port', 'web', '8080'))
        $env:PLAYWRIGHT_BASE_URL = 'http://' + ($address | Select-Object -Last 1).Trim()
        $env:PLAYWRIGHT_EMAIL = $env:BANKRUPTCY_TEST_EMAIL
        $env:PLAYWRIGHT_PASSWORD = $env:BANKRUPTCY_TEST_PASSWORD
        Push-Location (Join-Path $root 'frontend')
        try {
            & npm ci
            if ($LASTEXITCODE -ne 0) { throw 'npm ci failed.' }
            & npx playwright install --with-deps chromium
            if ($LASTEXITCODE -ne 0) { throw 'Playwright browser installation failed.' }
            & npm run test:e2e
            if ($LASTEXITCODE -ne 0) { throw 'Playwright browser tests failed.' }
            $browserResult = Get-Content (Join-Path $root 'artifacts/phase0/playwright-report.json') -Raw | ConvertFrom-Json
            if ($browserResult.stats.expected -lt 1 -or $browserResult.stats.unexpected -ne 0 -or
                $browserResult.stats.skipped -ne 0 -or $browserResult.stats.flaky -ne 0) {
                throw 'Playwright gate requires passed tests and zero skipped, failed, or flaky tests.'
            }
        }
        finally { Pop-Location }
    }
}
catch {
    & docker @compose ps -a
    & docker @compose logs --tail=30 db-init release-init api worker
    throw
}
finally {
    try {
        Invoke-E2eDocker ($compose + @('down', '--volumes'))
    }
    finally {
        foreach ($name in $previous.Keys) {
            [Environment]::SetEnvironmentVariable($name, $previous[$name], 'Process')
        }
        Remove-Item -LiteralPath $envFile.FullName
    }
}
