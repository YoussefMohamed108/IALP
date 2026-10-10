$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$RunId = [Guid]::NewGuid().ToString("N")
$SmokeRoot = Join-Path $env:TEMP "ialp-exe-smoke-$RunId"
[void](New-Item -ItemType Directory -Path $SmokeRoot)
$SmokeDatabase = Join-Path $SmokeRoot "ialp.db"
$env:IALP_HEADLESS = "1"
$env:IALP_PORT = "8765"
$env:IALP_DATABASE_URL = "sqlite:///$($SmokeDatabase.Replace('\', '/'))"
$env:IALP_STORAGE_DIR = Join-Path $SmokeRoot "uploads"
$env:IALP_CRASH_LOG = Join-Path $SmokeRoot "error.log"
$Executable = Join-Path $ProjectRoot "dist\IALP.exe"
$StartedAt = Get-Date
$Process = Start-Process -FilePath $Executable -PassThru -WindowStyle Hidden
try {
    # One-file extraction may be delayed by Windows Defender on first launch.
    $Deadline = (Get-Date).AddSeconds(90)
    do {
        if ($Process.HasExited) {
            $Crash = if (Test-Path -LiteralPath $env:IALP_CRASH_LOG) { Get-Content -Raw -LiteralPath $env:IALP_CRASH_LOG } else { "No crash log was written" }
            throw "Packaged process exited with code $($Process.ExitCode): $Crash"
        }
        try {
            $Health = Invoke-RestMethod -Uri "http://127.0.0.1:8765/api/health" -TimeoutSec 2
            break
        } catch {
            Start-Sleep -Milliseconds 250
        }
    } while ((Get-Date) -lt $Deadline)
    if (-not $Health -or $Health.database -ne "healthy" -or $Health.services.Count -ne 9) {
        throw "Packaged application health check failed"
    }
    $Page = Invoke-RestMethod -Uri "http://127.0.0.1:8765/" -TimeoutSec 5
    if ([string]$Page -notmatch "IALP Academic Portal") {
        throw "Packaged frontend smoke check failed"
    }
    $LoginBody = @{ email = "student@ialp.local"; password = "Student123!" } | ConvertTo-Json
    $Login = Invoke-RestMethod -Uri "http://127.0.0.1:8765/api/auth/login" -Method Post -Body $LoginBody -ContentType "application/json" -TimeoutSec 5
    $Settings = Invoke-RestMethod -Uri "http://127.0.0.1:8765/api/llm/settings" -Headers @{ Authorization = "Bearer $($Login.token)" } -TimeoutSec 5
    if ($Settings.provider -ne "ollama" -or $Settings.model -ne "qwen3.5:9b" -or -not $Settings.locked) {
        throw "Packaged fixed-model routing check failed"
    }
    Write-Output "Packaged executable smoke test passed"
} finally {
    if (-not $Process.HasExited) {
        Stop-Process -Id $Process.Id
        [void]$Process.WaitForExit(5000)
    }
    # PyInstaller one-file mode may replace the launcher with an extracted child.
    # Stop only IALP processes created by this smoke run and using this exact EXE.
    Get-Process -Name "IALP" -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -eq $Executable -and $_.StartTime -ge $StartedAt.AddSeconds(-1) } |
        Stop-Process -Force
}
