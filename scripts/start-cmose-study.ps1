$ErrorActionPreference = 'Stop'
$studyRoot = Split-Path -Parent $PSScriptRoot
$studyStatus = Join-Path $studyRoot 'data\models\engagement\cmose-transfer-study-20261014\status.json'
if ((Test-Path -LiteralPath $studyStatus) -and ((Get-Content -LiteralPath $studyStatus -Raw | ConvertFrom-Json).phase -eq 'complete')) {
    throw 'The CMOSE study is already complete. Do not rerun a completed experiment.'
}
$studyProcesses = Get-CimInstance Win32_Process | Where-Object {
    $_.Name -match '^python(w)?\.exe$' -and $_.CommandLine -match 'scripts\.train_engagement_cmose_transfer'
}
if ($studyProcesses) {
    $studyProcesses | Select-Object ProcessId, Name
    Write-Output 'The CMOSE study is already running; no duplicate was started.'
    exit 0
}
$studyPython = Join-Path $studyRoot '.venv\Scripts\python.exe'
$studyLogs = Join-Path $studyRoot 'data\logs'
New-Item -ItemType Directory -Path $studyLogs -Force | Out-Null
$studyStamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$studyStdout = Join-Path $studyLogs "engagement-cmose-$studyStamp.stdout.log"
$studyStderr = Join-Path $studyLogs "engagement-cmose-$studyStamp.stderr.log"
$studyProcess = Start-Process -FilePath $studyPython -ArgumentList @('-u', '-m', 'scripts.train_engagement_cmose_transfer') `
    -WorkingDirectory $studyRoot -WindowStyle Hidden -RedirectStandardOutput $studyStdout -RedirectStandardError $studyStderr -PassThru
[pscustomobject]@{ BootstrapProcessId = $studyProcess.Id; StandardOutput = $studyStdout; StandardError = $studyStderr }
