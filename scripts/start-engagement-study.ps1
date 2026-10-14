$ErrorActionPreference = 'Stop'
$studyRoot = Split-Path -Parent $PSScriptRoot
$studyPython = Join-Path $studyRoot '.venv\Scripts\python.exe'
$studyLogs = Join-Path $studyRoot 'data\logs'
New-Item -ItemType Directory -Force -Path $studyLogs | Out-Null
$studyStamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$studyStdout = Join-Path $studyLogs "engagement-backbones-$studyStamp.stdout.log"
$studyStderr = Join-Path $studyLogs "engagement-backbones-$studyStamp.stderr.log"
$studyProcess = Start-Process -FilePath $studyPython -ArgumentList @('-u', '-m', 'scripts.train_engagement_backbones') -WorkingDirectory $studyRoot -WindowStyle Hidden -RedirectStandardOutput $studyStdout -RedirectStandardError $studyStderr -PassThru
Write-Output "Study process: $($studyProcess.Id)"
Write-Output "Progress log: $studyStdout"
Write-Output "Diagnostic log: $studyStderr"
Write-Output 'Keep the PC awake. Check status.json; this launcher returning does not mean training is complete.'
