param([string]$ExecutableDirectory = 'dist-chat', [switch]$LiveQuiz)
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
if ($LiveQuiz) { $env:IALP_DEFAULT_TEXT_MODEL = 'qwen3.5:9b' }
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
    foreach ($feature in @('studyToday', 'assistantLanguage', 'assistantLevel', 'assistantCancel', 'backendAvailability', 'study-experience.css', 'calm-workspace.css', '/static/campus.js', 'geminiDiscoveryStatus', 'AI attachments')) {
        if ($page.Content -notmatch $feature) { throw ('Study workflow feature missing: ' + $feature) }
    }
    Invoke-WebRequest -UseBasicParsing -Uri ($baseUrl + '/static/study-experience.css') -TimeoutSec 5 | Out-Null
    $copyScript = Invoke-WebRequest -UseBasicParsing -Uri ($baseUrl + '/static/chat-output.js') -TimeoutSec 5
    if ($copyScript.Content -notmatch 'formatChatOutput') { throw 'Copy support not bundled' }
    foreach ($module in @('ui-utils.js', 'api-client.js', 'tool-results.js', 'llm-settings.js')) {
        if ($page.Content -notmatch ('/static/' + [regex]::Escape($module))) { throw ('Refactored module missing from page: ' + $module) }
        Invoke-WebRequest -UseBasicParsing -Uri ($baseUrl + '/static/' + $module) -TimeoutSec 5 | Out-Null
    }
    if ($page.Content -notmatch '/static/engagement-capture.js' -or $page.Content -notmatch 'engagementCaptureStatus') { throw 'Timed camera capture UI missing from executable' }
    $captureScript = Invoke-WebRequest -UseBasicParsing -Uri ($baseUrl + '/static/engagement-capture.js') -TimeoutSec 5
    if ($captureScript.Content -notmatch 'WINDOW_MS = 8800' -or $captureScript.Content -notmatch 'Camera stopped updating') { throw 'Timed camera sampling safeguards not bundled' }
    $login = Invoke-RestMethod -Uri ($baseUrl + '/api/auth/login') -Method Post -ContentType 'application/json' -Body (@{email='student@ialp.local'; password='Student123!'} | ConvertTo-Json)
    $headers = @{Authorization='Bearer ' + $login.token}
    $modelSettings = Invoke-RestMethod -Uri ($baseUrl + '/api/llm/cloud-settings') -Headers $headers
    if (-not $modelSettings.personal_mode -or -not $modelSettings.can_manage) { throw 'Personal student model settings unavailable' }
    $campusStatus = Invoke-RestMethod -Uri ($baseUrl + '/api/campus/status') -Headers $headers
    if ($campusStatus.connected) { throw 'Fresh desktop unexpectedly contains a campus session' }
    $guide = Invoke-WebRequest -UseBasicParsing -Uri ($baseUrl + '/project') -TimeoutSec 5
    if ($guide.Content -notmatch 'hardwareForm') { throw 'Project guide missing from package' }
    $courses = Invoke-RestMethod -Uri ($baseUrl + '/api/courses') -Headers $headers
    $chat = Invoke-RestMethod -Uri ($baseUrl + '/api/assistant/conversations') -Method Post -ContentType 'application/json' -Headers $headers -Body (@{course_id=$courses[0].id; title='Packaged chat test'} | ConvertTo-Json)
    if ($chat.title -ne 'Packaged chat test') { throw 'Conversation API did not persist title' }
    $saved = Invoke-RestMethod -Uri ($baseUrl + '/api/assistant/preferences') -Method Put -Headers $headers -ContentType 'application/json' -Body (@{response_style='concise'; language='Arabic'; explanation_level='beginner'; memory_enabled=$true; memory_notes='Use short worked examples'} | ConvertTo-Json)
    if ($saved.memory_notes -ne 'Use short worked examples') { throw 'Packaged memory preferences did not save' }
    if ($saved.language -ne 'Arabic' -or $saved.explanation_level -ne 'beginner') { throw 'Packaged language/level preferences did not save' }
    Invoke-RestMethod -Uri ($baseUrl + '/api/assistant/conversations/' + $chat.id + '/context') -Method Patch -Headers $headers -ContentType 'application/json' -Body '{"document_ids":[]}' | Out-Null
    Write-Output 'Packaged smoke passed: chat/memory, personal student settings, campus endpoint and bundled guide/calm UI. Startup seconds:'
    Write-Output ([Math]::Round(((Get-Date) - $startedAt).TotalSeconds, 2))
    if ($LiveQuiz) {
        $lecture = @'
[Slide 1] Supervised learning learns a mapping from labeled examples. Classification predicts a discrete class, while regression predicts a continuous value.
[Slide 2] Training data fits model parameters. Validation data selects hyperparameters. Test data estimates generalization and must not be used for model selection.
[Slide 3] Precision is true positives divided by predicted positives. Recall is true positives divided by actual positives. F1 is the harmonic mean of precision and recall.
[Slide 4] Overfitting occurs when a model fits training examples but generalizes poorly. Regularization and early stopping help limit overfitting.
[Slide 5] Gradient descent updates model parameters using gradients to reduce the loss. Backpropagation computes gradients by the chain rule.
'@
        $payload = @{require_model_output=$true; input=@{topic='Machine learning'; question_count=10; question_types=@('mcq'); documents=@(@{name='Public ML smoke fixture';text=$lecture})}} | ConvertTo-Json -Depth 8
        $quiz = Invoke-RestMethod -Uri ($baseUrl + '/api/tools/quiz-generator/run') -Method Post -Headers $headers -ContentType 'application/json' -Body $payload -TimeoutSec 240
        if ($quiz.source -ne 'ollama' -or $quiz.result.model_version -ne 'ollama:qwen3.5:9b') { throw 'Packaged quiz used the wrong backend' }
        if ($quiz.result.questions.Count -ne 10) { throw ('Packaged quiz returned ' + $quiz.result.questions.Count + '/10') }
        foreach ($question in $quiz.result.questions) {
            if ($question.options.Count -ne 4 -or $question.answer -notin $question.options -or -not $question.evidence_excerpt) { throw 'Packaged quiz failed its structural/evidence gate' }
        }
        Write-Output ('Packaged live Qwen quiz passed: 10/10 source-backed MCQs; latency ms: ' + $quiz.latency_ms)
    }
} finally {
    # Stop only this new executable's test processes, never the running desktop.
    Get-Process -Name IALP -ErrorAction SilentlyContinue | Where-Object {
        $_.Path -eq $executable -and $_.StartTime -ge $startedAt.AddSeconds(-1)
    } | Stop-Process
}
