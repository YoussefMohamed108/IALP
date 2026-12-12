# Starts the AI half of the hosted website on this PC: the AI backend
# (127.0.0.1:8876, connected to Supabase) and an HTTPS Cloudflare tunnel.
# The backend publishes the tunnel address to Supabase, so the website finds
# it without a Vercel redeploy. Start Ollama first only if you use it.
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$privateDirectory = Join-Path $PSScriptRoot 'private'
New-Item -ItemType Directory -Path $privateDirectory -Force | Out-Null
$pythonExecutable = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path $pythonExecutable)) { throw 'Create the .venv first (see deployment/WEBSITE.md).' }
if (-not (Test-Path (Join-Path $privateDirectory 'pc-backend.env'))) {
    throw 'Missing deployment/private/pc-backend.env. Copy deployment/pc-backend.env.example there and fill it in.'
}

if (Test-NetConnection -ComputerName 127.0.0.1 -Port 8876 -InformationLevel Quiet -WarningAction SilentlyContinue) {
    Write-Host 'Port 8876 is already in use; assuming the AI backend is already running.'
} else {
    $backend = Start-Process -FilePath $pythonExecutable -ArgumentList ('"' + (Join-Path $projectRoot 'scripts\pc_ai_backend.py') + '"') `
        -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $privateDirectory 'ai-backend.out.log') `
        -RedirectStandardError (Join-Path $privateDirectory 'ai-backend.err.log')
    $backend.Id | ConvertTo-Json | Out-File (Join-Path $privateDirectory 'ai-backend.pid.json') -Encoding utf8
    Write-Host ('AI backend starting. PID: ' + $backend.Id)
    $deadline = (Get-Date).AddSeconds(90)
    while (-not (Test-NetConnection -ComputerName 127.0.0.1 -Port 8876 -InformationLevel Quiet -WarningAction SilentlyContinue)) {
        if ($backend.HasExited) { throw 'The AI backend stopped. See deployment/private/ai-backend.err.log.' }
        if ((Get-Date) -gt $deadline) { throw 'The AI backend did not open port 8876 in time. See deployment/private/ai-backend.err.log.' }
        Start-Sleep -Seconds 2
    }
}

$tunnelPidFile = Join-Path $privateDirectory 'tunnel.pid.json'
$tunnelRunning = $false
if (Test-Path $tunnelPidFile) {
    $tunnelPid = Get-Content $tunnelPidFile -Raw | ConvertFrom-Json
    $tunnelRunning = [bool](Get-Process -Id $tunnelPid -ErrorAction SilentlyContinue | Where-Object { $_.ProcessName -like 'cloudflared*' })
}
if ($tunnelRunning) {
    Write-Host 'Cloudflare tunnel already running.'
} else {
    & (Join-Path $PSScriptRoot 'start-https-tunnel.ps1')
}
Write-Host ''
Write-Host 'Done. Within about 30 seconds the website shows "AI PC online".'
Write-Host 'Keep this PC awake (and Ollama running if you use it). Run stop-ai-pc.ps1 to stop.'
