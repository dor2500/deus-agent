# Builds dist/DEUS.exe. Usage: ./build.ps1 [-SkipTests]
param([switch]$SkipTests)

$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

function Invoke-Step([string]$Name, [scriptblock]$Command) {
    Write-Host "== $Name"
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "$Name failed with exit code $LASTEXITCODE" }
}

$python = Join-Path $PSScriptRoot 'venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    # CI provides the right Python on PATH; a workstation uses the launcher.
    if ($env:CI) { Invoke-Step 'Create environment' { python -m venv venv } }
    else { Invoke-Step 'Create environment' { py -3.12 -m venv venv } }
}

Invoke-Step 'Install dependencies' { & $python -m pip install --disable-pip-version-check -q -r requirements-dev.txt }
Invoke-Step 'Generate icon' { & $python scripts/make_icon.py }
if (-not $SkipTests) { Invoke-Step 'Run tests' { & $python -m pytest -q } }
Invoke-Step 'Build executable' { & $python -m PyInstaller --noconfirm --clean --log-level WARN deus.spec }

$exe = Get-Item (Join-Path $PSScriptRoot 'dist\DEUS.exe')
Write-Host ("Built {0} ({1:N1} MB)" -f $exe.FullName, ($exe.Length / 1MB))
