param([switch]$Mlflow, [switch]$Research)

$ErrorActionPreference = 'Stop'
if ($Mlflow -and $Research) { throw 'Use -Mlflow or -Research separately.' }
$root = $PSScriptRoot
$envFile = Join-Path $root '.env'

docker compose version --short
if ($LASTEXITCODE -ne 0) { throw 'Docker Compose v2 is required.' }
$engine = docker info --format '{{.OSType}}'
if ($LASTEXITCODE -ne 0 -or $engine -ne 'linux') { throw 'Start Docker with Linux containers and rerun this script.' }

if (-not (Test-Path -LiteralPath $envFile)) {
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $dbBytes = [byte[]]::new(24)
        $jwtBytes = [byte[]]::new(48)
        $rng.GetBytes($dbBytes)
        $rng.GetBytes($jwtBytes)
    }
    finally { $rng.Dispose() }
    $password = 'SqlA9-' + [BitConverter]::ToString($dbBytes).Replace('-', '').ToLowerInvariant()
    $jwtSecret = [BitConverter]::ToString($jwtBytes).Replace('-', '').ToLowerInvariant()
    $project = 'riskdesk-' + [guid]::NewGuid().ToString('N').Substring(0, 10)
    $config = @"
COMPOSE_PROJECT_NAME=$project
MSSQL_SA_PASSWORD=$password
DATABASE_URL='mssql+pyodbc://sa:${password}@mssql:1433/fin_distress?driver=ODBC+Driver+18+for+SQL+Server&TrustServerCertificate=yes'
REDIS_URL=redis://redis:6379/0
JWT_SECRET=$jwtSecret
CORS_ORIGINS='["http://127.0.0.1:5173","http://localhost:5173"]'
"@
    $file = [IO.File]::Open($envFile, [IO.FileMode]::CreateNew)
    try {
        $bytes = [Text.Encoding]::UTF8.GetBytes($config + "`n")
        $file.Write($bytes, 0, $bytes.Length)
    }
    finally { $file.Dispose() }
}

$compose = @('compose', '--project-directory', $root, '--env-file', $envFile,
    '-f', (Join-Path $root 'compose.yaml'), '-f', (Join-Path $root 'compose.override.yaml'))
if ($Research) {
    New-Item -ItemType Directory -Force (Join-Path $root 'artifacts') | Out-Null
    docker @compose --profile research run --build --rm --no-deps research
    exit $LASTEXITCODE
}
if ($Mlflow) { $compose += @('--profile', 'mlflow') }
docker @compose up --build --wait --wait-timeout 420
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$binding = docker @compose port web 8080
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "RiskDesk: http://$binding/"
