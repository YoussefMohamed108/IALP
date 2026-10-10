$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$pythonExecutable = Join-Path $projectRoot '.venv\Scripts\python.exe'
$backendScript = Join-Path $projectRoot 'scripts\web_backend.py'
$privateDirectory = Join-Path $PSScriptRoot 'private'
New-Item -ItemType Directory -Path $privateDirectory -Force | Out-Null
if (Test-NetConnection -ComputerName 127.0.0.1 -Port 8876 -InformationLevel Quiet -WarningAction SilentlyContinue) {
    Write-Host 'Port 8876 is already in use. Verify the existing backend before starting another.'
    exit 1
}
$backendProcess = Start-Process -FilePath $pythonExecutable -ArgumentList ('"' + $backendScript + '"') -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $privateDirectory 'backend.out.log') -RedirectStandardError (Join-Path $privateDirectory 'backend.err.log')
$backendProcess.Id | ConvertTo-Json | Out-File (Join-Path $privateDirectory 'backend.pid.json') -Encoding utf8
Write-Host ('PC backend started. PID: ' + $backendProcess.Id)
Write-Host 'Website owner login is saved locally in deployment/private/owner-login.json. Do not upload or share it.'
