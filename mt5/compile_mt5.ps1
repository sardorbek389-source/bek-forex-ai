param(
    [Parameter(Mandatory = $true)]
    [string]$MetaEditorPath,

    [Parameter(Mandatory = $true)]
    [string]$TerminalDataFolder
)

$ErrorActionPreference = "Stop"
$source = Join-Path $PSScriptRoot "BEK_GOLD_AI_MT5.mq5"

if (-not (Test-Path -LiteralPath $MetaEditorPath -PathType Leaf)) {
    throw "MetaEditor topilmadi: $MetaEditorPath"
}
if (-not (Test-Path -LiteralPath $TerminalDataFolder -PathType Container)) {
    throw "MT5 Data Folder topilmadi: $TerminalDataFolder"
}
if (-not (Test-Path -LiteralPath $source -PathType Leaf)) {
    throw "EA source topilmadi: $source"
}

$expertDir = Join-Path $TerminalDataFolder "MQL5\Experts\BEK_GOLD_AI"
New-Item -ItemType Directory -Force -Path $expertDir | Out-Null
$target = Join-Path $expertDir "BEK_GOLD_AI_MT5.mq5"
Copy-Item -LiteralPath $source -Destination $target -Force

Write-Host "MetaEditor compile: $target" -ForegroundColor Cyan
$process = Start-Process -FilePath $MetaEditorPath -ArgumentList @("/compile:`"$target`"", "/log") -Wait -PassThru
$logPath = [System.IO.Path]::ChangeExtension($target, ".log")

if (-not (Test-Path -LiteralPath $logPath -PathType Leaf)) {
    throw "MetaEditor log yaratmadi. MetaEditor ochilib xatoni ko'rsatgan bo'lishi mumkin."
}

$log = Get-Content -LiteralPath $logPath -Raw
Write-Host $log

if ($log -notmatch "(?i)0 errors") {
    throw "MetaEditor kompilyatsiyasi tasdiqlanmadi. Logni tekshiring: $logPath"
}

$compiled = [System.IO.Path]::ChangeExtension($target, ".ex5")
if (-not (Test-Path -LiteralPath $compiled -PathType Leaf)) {
    throw "Log 0 errors desa ham EX5 fayl topilmadi: $compiled"
}

Write-Host "SUCCESS: EX5 yaratildi: $compiled" -ForegroundColor Green
Write-Host "Warnings bo'lsa, ularni ham ko'rib chiqish kerak. Demo hisobda tekshiring."