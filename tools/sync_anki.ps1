param([int]$MinLapses = 3)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
$localConfig = Join-Path $projectRoot 'publish.local.json'
$pythonCommand = 'python'
if (Test-Path -LiteralPath $localConfig) {
    $config = Get-Content -LiteralPath $localConfig -Raw | ConvertFrom-Json
    if ($config.python) { $pythonCommand = $config.python }
}
& $pythonCommand (Join-Path $PSScriptRoot 'anki_sync.py') --min-lapses $MinLapses
if ($LASTEXITCODE -ne 0) { throw 'Anki sync failed.' }
& $pythonCommand (Join-Path $PSScriptRoot 'anki_install_backlinks.py')
if ($LASTEXITCODE -ne 0) { throw 'Anki backlinks refresh failed.' }
