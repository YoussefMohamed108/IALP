$ErrorActionPreference = 'Stop'
$facialRoot = Split-Path -Parent $PSScriptRoot
$facialReport = Join-Path $facialRoot 'data\models\engagement\facial-sequence-study-20261014\report.json'
if (Test-Path -LiteralPath $facialReport) { throw 'The facial study is complete. Do not restart it.' }
$facialProcesses = Get-CimInstance Win32_Process | Where-Object {
    $_.Name -match '^python(w)?\.exe$' -and $_.CommandLine -match 'scripts\.run_engagement_facial_pipeline'
}
if ($facialProcesses) {
    $facialProcesses | Select-Object ProcessId, Name
    Write-Output 'The existing facial pipeline is running; no duplicate started.'
    exit 0
}
$facialLogs = Join-Path $facialRoot 'data\logs'
New-Item -ItemType Directory -Path $facialLogs -Force | Out-Null
$facialStamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$facialStdout = Join-Path $facialLogs "engagement-facial-$facialStamp.stdout.log"
$facialStderr = Join-Path $facialLogs "engagement-facial-$facialStamp.stderr.log"
$facialProcess = Start-Process -FilePath (Join-Path $facialRoot '.venv\Scripts\python.exe') `
    -ArgumentList @('-u', '-m', 'scripts.run_engagement_facial_pipeline') -WorkingDirectory $facialRoot -WindowStyle Hidden `
    -RedirectStandardOutput $facialStdout -RedirectStandardError $facialStderr -PassThru
[pscustomobject]@{ BootstrapProcessId = $facialProcess.Id; StandardOutput = $facialStdout; StandardError = $facialStderr }
