param(
    [switch]$UseExecutable
)

$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$Python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
$ModelPath = Join-Path $ProjectRoot "data\models\Qwen3-4B"
$Executable = Join-Path $ProjectRoot "dist\IALP.exe"

if (-not (Test-Path -LiteralPath $Python)) {
    throw "Create the project virtual environment first. See README.md."
}
if (-not (Test-Path -LiteralPath (Join-Path $ModelPath "config.json"))) {
    throw "Qwen3-4B is not downloaded. See docs/PHASE1_AI_MODULES.md."
}
if ($UseExecutable -and -not (Test-Path -LiteralPath $Executable)) {
    throw "The packaged application does not exist. Run .\build.ps1 first."
}

# Desktop owns startup, readiness reporting, and cleanup. Never wait for Qwen
# in the launcher: the portal opens while the model warms in the background.
$PreviousAutoGPU = $env:IALP_AUTO_GPU
$PreviousModelMode = $env:IALP_MODEL_MODE
$PreviousProjectRoot = $env:IALP_PROJECT_ROOT
try {
    $env:IALP_AUTO_GPU = "1"
    $env:IALP_MODEL_MODE = "mock"
    $env:IALP_PROJECT_ROOT = $ProjectRoot
    Write-Host "Opening IALP. AI tools will prepare in the background."
    if ($UseExecutable) {
        & $Executable
    } else {
        & $Python (Join-Path $ProjectRoot "desktop.py")
    }
} finally {
    $env:IALP_AUTO_GPU = $PreviousAutoGPU
    $env:IALP_MODEL_MODE = $PreviousModelMode
    $env:IALP_PROJECT_ROOT = $PreviousProjectRoot
}
