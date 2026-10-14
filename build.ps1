param([switch]$SkipInstall, [string]$Destination = 'dist-desktop')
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
    if ($LASTEXITCODE -ne 0) { throw 'Failed to create Python environment' }
}

if (-not $SkipInstall) {
    & ".\.venv\Scripts\python.exe" -m pip install -r requirements-test.txt
    if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
}
& ".\.venv\Scripts\python.exe" scripts/build_app_icon.py
if ($LASTEXITCODE -ne 0) { throw 'Icon generation failed' }
& ".\.venv\Scripts\python.exe" scripts/check_source.py
if ($LASTEXITCODE -ne 0) { throw 'Source/UI checks failed; executable was not rebuilt' }
& ".\.venv\Scripts\python.exe" -m pytest tests -q
if ($LASTEXITCODE -ne 0) { throw 'Tests failed; executable was not rebuilt' }
& ".\.venv\Scripts\pyinstaller.exe" --clean --noconfirm --distpath $Destination --workpath build-desktop IALP.spec
if ($LASTEXITCODE -ne 0) { throw 'Executable packaging failed' }

Write-Host "Built: $ProjectRoot\$Destination\IALP.exe"
