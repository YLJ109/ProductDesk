param([switch]$Check, [switch]$Docker)

$ErrorActionPreference = 'Stop'
$backendPath = Join-Path $PSScriptRoot 'backend'
$pythonPath = Join-Path $backendPath '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) {
    throw 'Missing backend/.venv. Run uv sync in the backend directory first.'
}

$launchArguments = @('--frontend')
if ($Check) { $launchArguments += '--check' } else { $launchArguments += '--window' }
if ($Docker) { $launchArguments += '--docker' }

Push-Location -LiteralPath $backendPath
try {
    & $pythonPath -X utf8 -u -m scripts.start_backend @launchArguments
    $resultCode = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $resultCode
