# Stops only the processes started by start-ai-pc.ps1 (tracked by PID files).
$privateDirectory = Join-Path $PSScriptRoot 'private'
foreach ($name in 'ai-backend.pid.json', 'llama-server.pid.json', 'tunnel.pid.json') {
    $file = Join-Path $privateDirectory $name
    if (Test-Path $file) {
        $processId = Get-Content $file -Raw | ConvertFrom-Json
        $process = Get-Process -Id $processId -ErrorAction SilentlyContinue
        if ($process -and ($process.ProcessName -like 'python*' -or $process.ProcessName -like 'cloudflared*' -or $process.ProcessName -like 'llama-server*')) {
            Stop-Process -Id $processId
            Write-Host ('Stopped ' + $process.ProcessName + ' (' + $processId + ')')
        }
        Remove-Item $file
    }
}
