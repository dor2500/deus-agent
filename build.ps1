# Builds dist/DEUS.exe and dist/DEUS-setup.exe. Usage: ./build.ps1 [-SkipTests]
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
Invoke-Step 'Generate terms' { & $python scripts/make_terms.py }
if (-not $SkipTests) { Invoke-Step 'Run tests' { & $python -m pytest -q } }
Invoke-Step 'Build executable' { & $python -m PyInstaller --noconfirm --clean --log-level WARN deus.spec }

# The version shown in the window is the single source for the installer.
$page = Get-Content -Raw -Encoding utf8 ui/index.html
if ($page -notmatch 'V(\d+\.\d+(?:\.\d+)?)<') { throw 'No version found in ui/index.html' }
$version = $Matches[1]
if ($version.Split('.').Count -eq 2) { $version += '.0' }

$iscc = @("${env:ProgramFiles(x86)}", $env:ProgramFiles, "$env:LOCALAPPDATA\Programs") |
    ForEach-Object { Join-Path $_ 'Inno Setup 6\ISCC.exe' } | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw 'Inno Setup 6.7 or newer is needed for the installer: https://jrsoftware.org/isdl.php' }
Invoke-Step 'Build installer' { & $iscc /Qp "/DAppVersion=$version" installer/deus.iss }

foreach ($name in 'DEUS.exe', 'DEUS-setup.exe') {
    $file = Get-Item (Join-Path $PSScriptRoot "dist\$name")
    Write-Host ("Built {0} ({1:N1} MB)" -f $file.FullName, ($file.Length / 1MB))
}
