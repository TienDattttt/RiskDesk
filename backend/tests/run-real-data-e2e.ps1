param([switch]$BackendRegression, [switch]$SkipBuild)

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
        Invoke-E2eDocker ($compose + @('build', 'api', 'web', 'mlflow'))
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
    Invoke-E2eDocker @('exec', $runner, 'python', '-m', 'pip', '--no-cache-dir', 'install', '-q',
        'financial-distress-backend[test]')
    Invoke-E2eDocker @('exec', $runner, 'python', '/workspace/backend/tests/real_data_e2e.py')
    Invoke-E2eDocker @('exec', $runner, 'python', '-m', 'unittest', 'discover', '-s', '/workspace/research/bankruptcy/tests')

    if ($BackendRegression) {
        $regression = @'
export MSSQL_TEST_DATABASE_URL=$(python -c "from app.core.config import get_settings; from sqlalchemy import make_url; from app.db.bootstrap import ensure_database; url=make_url(get_settings().database_url).set(database='fin_distress_regression'); ensure_database(url); print(url.render_as_string(hide_password=False))")
export REDIS_TEST_URL=redis://redis:6379/1
unset MODEL_ARTIFACTS_DIR
python -m pytest -p no:cacheprovider /workspace/backend/tests -ra --tb=short --junitxml=/tmp/regressions.xml
python -c "from xml.etree import ElementTree; tree=ElementTree.parse('/tmp/regressions.xml'); assert not tree.findall('.//skipped'), 'Regression suite skipped tests'"
'@
        Invoke-E2eDocker @('exec', $runner, 'sh', '-ec', $regression)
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
