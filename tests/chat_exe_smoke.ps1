param([string]$ExecutableDirectory = 'dist-chat')
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$executable = Join-Path $projectRoot ($ExecutableDirectory + '\IALP.exe')
$testPort = 8894
if (Get-NetTCPConnection -LocalPort $testPort -State Listen -ErrorAction SilentlyContinue) { throw 'Isolated test port is already in use' }
$testDirectory = Join-Path $projectRoot ('tmp\chat-exe-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $testDirectory | Out-Null
$env:IALP_HEADLESS = '1'
$env:IALP_PORT = [string]$testPort
$env:IALP_PROJECT_ROOT = $projectRoot
$env:IALP_PUBLIC_MODE = '0'
$env:IALP_DATABASE_URL = 'sqlite:///' + (Join-Path $testDirectory 'test.db').Replace('\','/')
$env:IALP_STORAGE_DIR = Join-Path $testDirectory 'uploads'
$env:IALP_CRASH_LOG = Join-Path $testDirectory 'error.log'
$startedAt = Get-Date
$testProcess = Start-Process -FilePath $executable -WindowStyle Hidden -PassThru
try {
    $deadline = (Get-Date).AddSeconds(45)
    $baseUrl = 'http://127.0.0.1:' + $testPort
    $health = $null
    do {
        if ($testProcess.HasExited) { throw 'Isolated executable exited before becoming ready' }
        try { $health = Invoke-RestMethod -Uri ($baseUrl + '/api/health') -TimeoutSec 1; break } catch { Start-Sleep -Milliseconds 250 }
    } while ((Get-Date) -lt $deadline)
    if (-not $health) { throw 'Packaged server did not start within the test deadline' }
    $page = Invoke-WebRequest -UseBasicParsing -Uri $baseUrl -TimeoutSec 5
    if ($page.Content -notmatch 'assistantHistory' -or $page.Content -notmatch '/static/chat-output.js') { throw 'New chat UI missing from executable' }
    if ($page.Content -notmatch 'assistant-tool-rail' -or $page.Content -notmatch 'specializedToolsToggle') { throw 'Specialized-tools side panel missing from executable' }
    foreach ($feature in @('studyToday', 'assistantLanguage', 'assistantLevel', 'assistantCancel', 'backendAvailability', 'study-experience.css')) {
        if ($page.Content -notmatch $feature) { throw ('Study workflow feature missing: ' + $feature) }
    }
    Invoke-WebRequest -UseBasicParsing -Uri ($baseUrl + '/static/study-experience.css') -TimeoutSec 5 | Out-Null
    $copyScript = Invoke-WebRequest -UseBasicParsing -Uri ($baseUrl + '/static/chat-output.js') -TimeoutSec 5
    if ($copyScript.Content -notmatch 'formatChatOutput') { throw 'Copy support not bundled' }
    $login = Invoke-RestMethod -Uri ($baseUrl + '/api/auth/login') -Method Post -ContentType 'application/json' -Body (@{email='student@ialp.local'; password='Student123!'} | ConvertTo-Json)
    $headers = @{Authorization='Bearer ' + $login.token}
    $courses = Invoke-RestMethod -Uri ($baseUrl + '/api/courses') -Headers $headers
    $chat = Invoke-RestMethod -Uri ($baseUrl + '/api/assistant/conversations') -Method Post -ContentType 'application/json' -Headers $headers -Body (@{course_id=$courses[0].id; title='Packaged chat test'} | ConvertTo-Json)
    if ($chat.title -ne 'Packaged chat test') { throw 'Conversation API did not persist title' }
    $saved = Invoke-RestMethod -Uri ($baseUrl + '/api/assistant/preferences') -Method Put -Headers $headers -ContentType 'application/json' -Body (@{response_style='concise'; language='Arabic'; explanation_level='beginner'; memory_enabled=$true; memory_notes='Use short worked examples'} | ConvertTo-Json)
    if ($saved.memory_notes -ne 'Use short worked examples') { throw 'Packaged memory preferences did not save' }
    if ($saved.language -ne 'Arabic' -or $saved.explanation_level -ne 'beginner') { throw 'Packaged language/level preferences did not save' }
    Invoke-RestMethod -Uri ($baseUrl + '/api/assistant/conversations/' + $chat.id + '/context') -Method Patch -Headers $headers -ContentType 'application/json' -Body '{"document_ids":[]}' | Out-Null
    Write-Output 'Packaged chat smoke passed: isolated server, conversation API, memory and bundled copy/UI files.'
} finally {
    # Stop only this new executable's test processes, never the running desktop.
    Get-Process -Name IALP -ErrorAction SilentlyContinue | Where-Object {
        $_.Path -eq $executable -and $_.StartTime -ge $startedAt.AddSeconds(-1)
    } | Stop-Process
}
