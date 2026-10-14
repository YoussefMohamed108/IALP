param([switch]$Apply, [string]$ArchiveRoot)
$ErrorActionPreference = 'Stop'
$ProjectRoot = [IO.Path]::GetFullPath((Split-Path -Parent $PSScriptRoot))
$ProjectPrefix = $ProjectRoot + [IO.Path]::DirectorySeparatorChar
$BackupParent = Join-Path (Split-Path -Parent $ProjectRoot) 'refactor-backups'
if (-not $ArchiveRoot) {
    $ArchiveRoot = Join-Path $BackupParent ('generated-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '-' + [Guid]::NewGuid().ToString('N').Substring(0,8))
}
$ArchiveRoot = [IO.Path]::GetFullPath($ArchiveRoot)
if (-not $ArchiveRoot.StartsWith(([IO.Path]::GetFullPath($BackupParent) + [IO.Path]::DirectorySeparatorChar), [StringComparison]::OrdinalIgnoreCase)) {
    throw 'The recovery archive must be a new directory inside Grad/refactor-backups.'
}
if (Test-Path -LiteralPath $ArchiveRoot) { throw 'Archive already exists; refusing to overwrite it.' }

function Assert-UnlinkedPath([string]$Path) {
    $Current = [IO.Path]::GetFullPath($Path)
    while (Test-Path -LiteralPath $Current) {
        if ((Get-Item -LiteralPath $Current -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw ('Refusing linked path or ancestor: ' + $Current)
        }
        $Parent = Split-Path -Parent $Current
        if (-not $Parent -or $Parent -eq $Current) { break }
        $Current = $Parent
    }
}
Assert-UnlinkedPath $ProjectRoot
Assert-UnlinkedPath $BackupParent

# Deliberate allow-list: never traverse data, output, .venv, .git or private config.
$Candidates = [Collections.Generic.List[string]]::new()
foreach ($Relative in @(
    'build/IALP', 'build/guide-safe-tunnel', 'build/tunnel-connect-20261006',
    'build/tunnel-launcher', 'build/tunnel-launcher-20261006', 'build/tunnel-launcher-fix-20261006',
    'build-desktop/IALP', 'build-engagement-review/IALP'
)) {
    $Target = Join-Path $ProjectRoot $Relative
    if (Test-Path -LiteralPath $Target) { Assert-UnlinkedPath $Target }
    if ((Test-Path -LiteralPath $Target) -and (Get-ChildItem -LiteralPath $Target -Recurse -File -Filter '*.toc' | Select-Object -First 1)) {
        $Candidates.Add($Target)
    }
}
foreach ($Directory in @('app','ai_services','scripts','tests')) {
    Assert-UnlinkedPath (Join-Path $ProjectRoot $Directory)
    Get-ChildItem -LiteralPath (Join-Path $ProjectRoot $Directory) -Directory -Recurse -Filter '__pycache__' |
        ForEach-Object { $Candidates.Add($_.FullName) }
}
foreach ($Relative in @('__pycache__','.pytest_cache','.ruff_cache')) {
    $Target = Join-Path $ProjectRoot $Relative
    if (Test-Path -LiteralPath $Target) { $Candidates.Add($Target) }
}
# The prefix comes exclusively from tests/conftest.py, never user uploads.
$Cutoff = (Get-Date).AddHours(-1)
Assert-UnlinkedPath (Join-Path $ProjectRoot 'tmp')
if (Test-Path -LiteralPath (Join-Path $ProjectRoot 'tmp')) {
    Get-ChildItem -LiteralPath (Join-Path $ProjectRoot 'tmp') -Directory -Filter 'regression-tests-*' |
        Where-Object { $_.LastWriteTime -lt $Cutoff } | ForEach-Object { $Candidates.Add($_.FullName) }
}
$Duplicate = Join-Path $ProjectRoot 'dist-candidate/IALP.exe'
$Retained = Join-Path $ProjectRoot 'dist/IALP.exe'
if ((Test-Path -LiteralPath $Duplicate) -and (Test-Path -LiteralPath $Retained) -and
    (Get-FileHash -LiteralPath $Duplicate).Hash -eq (Get-FileHash -LiteralPath $Retained).Hash) {
    $Candidates.Add($Duplicate)
}

$Manifest = foreach ($Candidate in ($Candidates | Sort-Object -Unique)) {
    $Target = (Resolve-Path -LiteralPath $Candidate).Path
    if (-not $Target.StartsWith($ProjectPrefix, [StringComparison]::OrdinalIgnoreCase)) { throw 'Target escaped the project.' }
    Assert-UnlinkedPath $Target
    $Item = Get-Item -LiteralPath $Target -Force
    $Descendants = if ($Item.PSIsContainer) { @(Get-ChildItem -LiteralPath $Target -Recurse -Force) } else { @() }
    if (@($Item) + $Descendants | Where-Object { $_.Attributes -band [IO.FileAttributes]::ReparsePoint }) { throw ('Refusing linked target: ' + $Target) }
    $Files = if ($Item.PSIsContainer) { @($Descendants | Where-Object { -not $_.PSIsContainer }) } else { @($Item) }
    [PSCustomObject]@{
        Path = [IO.Path]::GetRelativePath($ProjectRoot, $Target)
        Bytes = [long](($Files | Measure-Object Length -Sum).Sum)
        Files = @($Files | ForEach-Object { [PSCustomObject]@{
            Path = [IO.Path]::GetRelativePath($ProjectRoot, $_.FullName)
            SHA256 = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash
            Bytes = $_.Length
        } })
    }
}
$Total = [long](($Manifest | Measure-Object Bytes -Sum).Sum)
Write-Output ('Candidates: ' + @($Manifest).Count + '; files: ' + @($Manifest.Files).Count + '; MiB: ' + [math]::Round($Total / 1MB, 2))
if (-not $Apply) {
    Write-Output 'Dry run only. Use -Apply to move these verified generated files to a recovery archive.'
    $Manifest | Select-Object Path,Bytes | Format-Table -AutoSize
    return
}
# Do not race a training, test or packaging process. No processes are stopped.
$Running = @(Get-CimInstance Win32_Process | Where-Object { $_.Name -in @('python.exe','pythonw.exe','pyinstaller.exe','IALP.exe') })
if ($Running.Count) { throw 'Close Python/IALP training, test, app and packaging processes before cleanup.' }
New-Item -ItemType Directory -Path $ArchiveRoot | Out-Null
$Manifest | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $ArchiveRoot 'manifest.json') -Encoding utf8
foreach ($Entry in $Manifest) {
    $Source = Join-Path $ProjectRoot $Entry.Path
    $Destination = Join-Path $ArchiveRoot $Entry.Path
    New-Item -ItemType Directory -Path (Split-Path -Parent $Destination) -Force | Out-Null
    Move-Item -LiteralPath $Source -Destination $Destination
    foreach ($File in $Entry.Files) {
        if ((Get-FileHash -LiteralPath (Join-Path $ArchiveRoot $File.Path)).Hash -ne $File.SHA256) {
            throw ('Recovery copy verification failed: ' + $File.Path)
        }
    }
}
Write-Output ('Removed from project, recoverable at: ' + $ArchiveRoot)
