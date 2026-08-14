$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location -LiteralPath $ProjectRoot

if (-not (Test-Path -LiteralPath ".venv")) {
    $Python313 = Join-Path $env:LOCALAPPDATA "Programs\Python\Python313\python.exe"
    if (Test-Path -LiteralPath $Python313) {
        & $Python313 -m venv .venv
    } else {
        py -3 -m venv .venv
    }
}

& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip
& ".\.venv\Scripts\python.exe" -m pip install -r requirements.txt -r requirements-build.txt
& ".\.venv\Scripts\python.exe" -m pytest
& ".\.venv\Scripts\pyinstaller.exe" --clean --noconfirm IALP.spec

Write-Host "Built: $ProjectRoot\dist\IALP.exe"
