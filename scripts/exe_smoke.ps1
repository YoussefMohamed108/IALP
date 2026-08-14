$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$env:IALP_HEADLESS = "1"
$env:IALP_PORT = "8765"
$env:IALP_DATABASE_URL = "sqlite:///$($ProjectRoot.Replace('\', '/'))/build/exe-smoke.db"
$env:IALP_STORAGE_DIR = Join-Path $ProjectRoot "build\exe-smoke-uploads"
$env:IALP_CRASH_LOG = Join-Path $ProjectRoot "build\exe-smoke-error.log"
$Executable = Join-Path $ProjectRoot "dist\IALP.exe"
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
    Write-Output "Packaged executable smoke test passed"
} finally {
    if (-not $Process.HasExited) {
        Stop-Process -Id $Process.Id
        [void]$Process.WaitForExit(5000)
    }
}
