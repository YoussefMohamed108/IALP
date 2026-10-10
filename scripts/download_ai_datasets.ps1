param(
    [string]$DatasetRoot = (Join-Path $PSScriptRoot "..\data\datasets\raw")
)

$ErrorActionPreference = "Stop"
$DatasetRoot = [System.IO.Path]::GetFullPath($DatasetRoot)

function Ensure-Directory {
    param([Parameter(Mandatory)][string]$Path)
    if (-not (Test-Path -LiteralPath $Path)) {
        New-Item -ItemType Directory -Path $Path -Force | Out-Null
    }
}

function Download-File {
    param(
        [Parameter(Mandatory)][string]$Uri,
        [Parameter(Mandatory)][string]$OutputPath
    )

    Ensure-Directory (Split-Path -Parent $OutputPath)
    if ((Test-Path -LiteralPath $OutputPath) -and ((Get-Item -LiteralPath $OutputPath).Length -gt 0)) {
        Write-Host "SKIP  $OutputPath"
        return
    }

    Write-Host "GET   $Uri"
    & curl.exe --fail --location --retry 5 --retry-delay 3 --continue-at - --output $OutputPath $Uri
    if ($LASTEXITCODE -ne 0) {
        throw "Download failed ($LASTEXITCODE): $Uri"
    }
}

function Expand-ZipOnce {
    param(
        [Parameter(Mandatory)][string]$Archive,
        [Parameter(Mandatory)][string]$Destination
    )

    $marker = Join-Path $Destination ".extracted"
    if (Test-Path -LiteralPath $marker) {
        Write-Host "SKIP  already extracted: $Archive"
        return
    }
    Ensure-Directory $Destination
    Write-Host "UNZIP $Archive"
    Expand-Archive -LiteralPath $Archive -DestinationPath $Destination -Force
    New-Item -ItemType File -Path $marker -Force | Out-Null
}

function Expand-TarGzOnce {
    param(
        [Parameter(Mandatory)][string]$Archive,
        [Parameter(Mandatory)][string]$Destination
    )

    $marker = Join-Path $Destination ".extracted"
    if (Test-Path -LiteralPath $marker) {
        Write-Host "SKIP  already extracted: $Archive"
        return
    }
    Ensure-Directory $Destination
    Write-Host "UNTAR $Archive"
    & tar.exe -xzf $Archive -C $Destination
    if ($LASTEXITCODE -ne 0) { throw "Tar extraction failed ($LASTEXITCODE): $Archive" }
    New-Item -ItemType File -Path $marker -Force | Out-Null
}

function Clone-Repository {
    param(
        [Parameter(Mandatory)][string]$Uri,
        [Parameter(Mandatory)][string]$Destination
    )

    if (Test-Path -LiteralPath (Join-Path $Destination ".git")) {
        Write-Host "SKIP  repository already present: $Destination"
        return
    }
    Ensure-Directory (Split-Path -Parent $Destination)
    Write-Host "CLONE $Uri"
    & git clone --depth 1 $Uri $Destination
    if ($LASTEXITCODE -ne 0) {
        throw "Git clone failed ($LASTEXITCODE): $Uri"
    }
    & git -C $Destination lfs pull
    if ($LASTEXITCODE -ne 0) {
        throw "Git LFS pull failed ($LASTEXITCODE): $Uri"
    }
}

Ensure-Directory $DatasetRoot

# Quiz generation
$sciq = Join-Path $DatasetRoot "quiz\sciq"
Download-File "https://huggingface.co/datasets/allenai/sciq/resolve/main/data/train-00000-of-00001.parquet?download=true" (Join-Path $sciq "train.parquet")
Download-File "https://huggingface.co/datasets/allenai/sciq/resolve/main/data/validation-00000-of-00001.parquet?download=true" (Join-Path $sciq "validation.parquet")
Download-File "https://huggingface.co/datasets/allenai/sciq/resolve/main/data/test-00000-of-00001.parquet?download=true" (Join-Path $sciq "test.parquet")

# Automated grading
$asap = Join-Path $DatasetRoot "grading\asap2"
$asapArchive = Join-Path $asap "asap-2-0.zip"
try {
    Download-File "https://www.kaggle.com/api/v1/datasets/download/lburleigh/asap-2-0" $asapArchive
    Expand-ZipOnce $asapArchive (Join-Path $asap "files")
} catch {
    Write-Warning "ASAP 2.0 requires Kaggle authentication or manual acceptance: $($_.Exception.Message)"
}

# Slide/document summarization
Clone-Repository "https://github.com/allenai/scitldr.git" (Join-Path $DatasetRoot "summarization\scitldr")

# Dropout prediction
$uci = Join-Path $DatasetRoot "dropout\uci_student_dropout"
$uciArchive = Join-Path $uci "dataset.zip"
Download-File "https://archive.ics.uci.edu/static/public/697/predict+students+dropout+and+academic+success.zip" $uciArchive
Expand-ZipOnce $uciArchive (Join-Path $uci "files")

$oulad = Join-Path $DatasetRoot "dropout\oulad"
$ouladArchive = Join-Path $oulad "anonymisedData.zip"
Download-File "https://schools.stem.open.ac.uk/cdn/files/anonymisedData.zip" $ouladArchive
Expand-ZipOnce $ouladArchive (Join-Path $oulad "files")

# Learning-path recommendation and adaptive difficulty
$ednet = Join-Path $DatasetRoot "knowledge_tracing\ednet"
Ensure-Directory $ednet
$python = (Get-Command python.exe -ErrorAction Stop).Source
& $python -m gdown --version *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Host "INSTALL gdown (Google Drive downloader)"
    & $python -m pip install --user gdown
    if ($LASTEXITCODE -ne 0) { throw "Could not install gdown" }
}
$ednetFiles = @(
    @{ Id = "1AmGcOs5U31wIIqvthn9ARqJMrMTFTcaw"; Name = "EdNet-KT1.zip" },
    @{ Id = "1qQQshbzyULW5RjMi7u-IhUr2dT_6uMXA"; Name = "EdNet-KT2.zip" },
    @{ Id = "1TVyGIWU1Mn3UCjjeD6bcZ57YspByUV7-"; Name = "EdNet-KT3.zip" },
    @{ Id = "1HHZwpeqMSowWhgEu0URBQQ3FizR9o9mT"; Name = "EdNet-KT4.zip" },
    @{ Id = "117aYJAWG3GU48suS66NPaB82HwFj6xWS"; Name = "EdNet-Contents.zip" }
)
foreach ($file in $ednetFiles) {
    $output = Join-Path $ednet $file.Name
    if ((Test-Path -LiteralPath $output) -and ((Get-Item -LiteralPath $output).Length -gt 0)) {
        Write-Host "SKIP  $output"
        continue
    }
    Write-Host "GDOWN $($file.Name)"
    & $python -m gdown $file.Id --output $output
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "EdNet download failed: $($file.Name)"
    }
}
Clone-Repository "https://github.com/riiid/ednet.git" (Join-Path $ednet "documentation")

# Open ASSISTments alternative: knowledge tracing with rich question/concept metadata.
$xes = Join-Path $DatasetRoot "knowledge_tracing\xes3g5m"
Ensure-Directory $xes
$xesArchive = Join-Path $xes "XES3G5M.tar.gz"
if (-not ((Test-Path -LiteralPath $xesArchive) -and ((Get-Item -LiteralPath $xesArchive).Length -gt 0))) {
    Write-Host "GDOWN XES3G5M.tar.gz"
    & $python -m gdown "1eFiIYyh5O2V90RA0brammGH6EpHvPDQe" --output $xesArchive
    if ($LASTEXITCODE -ne 0) { throw "XES3G5M download failed" }
} else {
    Write-Host "SKIP  $xesArchive"
}
Expand-TarGzOnce $xesArchive (Join-Path $xes "files")
Clone-Repository "https://github.com/ai4ed/XES3G5M.git" (Join-Path $xes "documentation")

# Plagiarism and machine-generated text detection
$pan = Join-Path $DatasetRoot "integrity\pan_pc_11"
Ensure-Directory $pan
try {
    $record = Invoke-RestMethod -Uri "https://zenodo.org/api/records/3250095"
    foreach ($file in $record.files) {
        Download-File $file.links.self (Join-Path $pan $file.key)
    }

    $panExtracted = Join-Path $pan "files\pan-plagiarism-corpus-2011"
    if (-not (Test-Path -LiteralPath $panExtracted)) {
        $unrarCommand = Get-Command unrar.exe -ErrorAction SilentlyContinue
        $unrarPath = if ($unrarCommand) { $unrarCommand.Source } else { $null }
        if (-not $unrarPath -and (Test-Path -LiteralPath "C:\Program Files\WinRAR\UnRAR.exe")) {
            $unrarPath = "C:\Program Files\WinRAR\UnRAR.exe"
        }
        if ($unrarPath) {
            $panFiles = Join-Path $pan "files"
            Ensure-Directory $panFiles
            Write-Host "UNRAR PAN-PC-11"
            & $unrarPath x -o+ -inul (Join-Path $pan "pan-plagiarism-corpus-2011.part1.rar") "$panFiles\"
            if ($LASTEXITCODE -ne 0) { throw "PAN-PC-11 extraction failed ($LASTEXITCODE)" }
        } else {
            Write-Warning "PAN-PC-11 downloaded but UnRAR is unavailable; extract part1 with both parts in the same directory."
        }
    }
} catch {
    Write-Warning "PAN-PC-11 download failed: $($_.Exception.Message)"
}
Clone-Repository "https://github.com/mbzuai-nlp/M4.git" (Join-Path $DatasetRoot "integrity\m4")
Clone-Repository "https://github.com/Hello-SimpleAI/chatgpt-comparison-detection.git" (Join-Path $DatasetRoot "integrity\hc3")
Clone-Repository "https://huggingface.co/datasets/Hello-SimpleAI/HC3" (Join-Path $DatasetRoot "integrity\hc3_dataset")

# RAG tutor evaluation
Clone-Repository "https://github.com/ParticleMedia/RAGTruth.git" (Join-Path $DatasetRoot "rag\ragtruth")
$scifact = Join-Path $DatasetRoot "rag\beir_scifact"
$scifactArchive = Join-Path $scifact "scifact.zip"
Download-File "https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/scifact.zip" $scifactArchive
Expand-ZipOnce $scifactArchive (Join-Path $scifact "files")

# DAiSEE must be obtained personally through the provider's research-use form.
$daisee = Join-Path $DatasetRoot "engagement\daisee"
$daiseeArchive = Join-Path $daisee "DAiSEE.zip"
if (Test-Path -LiteralPath $daiseeArchive) {
    Expand-ZipOnce $daiseeArchive (Join-Path $daisee "files")
} else {
    Write-Warning "DAiSEE.zip is not present; obtain it through the official research-use form."
}

Write-Host "Dataset acquisition finished: $DatasetRoot"
