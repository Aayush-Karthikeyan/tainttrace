param(
    [Parameter(Position=0)]
    [ValidateSet('check', 'build', 'start', 'status', 'token', 'logs', 'stop', 'restart',
                 'observe-enable', 'observe-start', 'observe-stop', 'observe-disable', 'observe-logs')]
    [string]$Command = 'status',
    [Parameter(Position=1)]
    [ValidateSet('db', 'migrate', 'scripted-model', 'api', 'worker', 'web', 'door',
                 'prometheus', 'grafana', 'grafana-door')]
    [string]$Service
)

# The scripted container demonstration. The native application is started with local.ps1.
$projectRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { $python = 'python' }

$arguments = @('-B', (Join-Path $PSScriptRoot 'compose.py'), $Command)
if ($Service) { $arguments += $Service }
& $python @arguments
exit $LASTEXITCODE
