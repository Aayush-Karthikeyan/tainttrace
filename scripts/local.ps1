param(
    [Parameter(Position=0)]
    [ValidateSet('check', 'start', 'status')]
    [string]$Command = 'start',
    [switch]$Initialize,
    [switch]$Rebuild
)

$projectRoot = Split-Path -Parent $PSScriptRoot
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    Write-Error 'Create the pinned Python environment using the README first.'
    exit 1
}

$arguments = @('-B', (Join-Path $PSScriptRoot 'local.py'), $Command)
if ($Initialize) { $arguments += '--initialize' }
if ($Rebuild) { $arguments += '--rebuild' }
& $python @arguments
exit $LASTEXITCODE
