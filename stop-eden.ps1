
[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$projectRoot = [System.IO.Path]::GetFullPath($PSScriptRoot)
$statePath = Join-Path (Join-Path $projectRoot ".eden") "processes.json"
$commonScript = Join-Path $projectRoot "scripts\Eden.Processes.ps1"

if (-not (Test-Path -LiteralPath $commonScript)) {
    Write-Warning "缺少进程管理脚本。没有执行任何进程终止操作。"
    exit 1
}

. $commonScript
Write-Host "正在安全停止 Project Eden……" -ForegroundColor Cyan
$stopped = Stop-EdenProcessState -StatePath $statePath
if (-not $stopped) { exit 1 }
Write-Host "Project Eden 已停止。" -ForegroundColor Green
