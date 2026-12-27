# Put this project's Node.js first in PATH, for the current terminal only.
# Run it with a leading dot:  . .\scripts\use-tools.ps1
$settings = Join-Path (Split-Path -Parent $PSScriptRoot) '.local\app\tools.json'
if (-not (Test-Path -LiteralPath $settings -PathType Leaf)) { throw "Create $settings first. See docs/setup.md." }
$folder = (Get-Content -LiteralPath $settings -Raw | ConvertFrom-Json).TAINTTRACE_NODE_BIN
if (-not $folder) { throw "$settings has no TAINTTRACE_NODE_BIN." }
if (-not (Test-Path -LiteralPath (Join-Path $folder 'node.exe') -PathType Leaf)) { throw "node.exe is not in $folder." }
$env:Path = "$folder;$env:Path"
Write-Output "Node.js $(node --version) and npm $(npm.cmd --version) are active in this terminal."
