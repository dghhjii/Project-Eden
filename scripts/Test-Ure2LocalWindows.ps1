[CmdletBinding()]
param([Parameter(Mandatory=$true)][ValidatePattern('^[0-9a-f]{40}$')][string]$ExpectedSha)
# Local-only acceptance of the checked-out candidate. No GitHub Actions calls.
# Run with PowerShell 7 from the isolated detached worktree.
$ErrorActionPreference = "Stop"
$root = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
Set-Location -LiteralPath $root
$actual = (git rev-parse HEAD).Trim()
if ($LASTEXITCODE -ne 0 -or $actual -ne $ExpectedSha) { throw "Candidate SHA mismatch." }
$branchName = git branch --show-current
if ($LASTEXITCODE -ne 0 -or $branchName) { throw "Detached acceptance worktree required." }
$gitDir = (git rev-parse --absolute-git-dir).Trim()
$common = (git rev-parse --path-format=absolute --git-common-dir).Trim()
if ($LASTEXITCODE -ne 0 -or $gitDir -eq $common) { throw "Linked isolated worktree required." }
if ((git status --porcelain --untracked-files=no)) { throw "Tracked files changed before acceptance." }
if (Test-Path -LiteralPath ".env") {
    if ((Get-FileHash -LiteralPath ".env").Hash -ne (Get-FileHash -LiteralPath ".env.example").Hash) {
        throw "Refuse non-example .env in acceptance worktree."
    }
}
if (Test-Path -LiteralPath ".eden/processes.json") { throw "Use a fresh isolated launcher worktree." }
function Test-PortOccupied([int]$Port) {
    $client = [System.Net.Sockets.TcpClient]::new()
    try { $client.Connect("127.0.0.1", $Port); return $true }
    catch [System.Net.Sockets.SocketException] { return $false }
    finally { $client.Dispose() }
}
if ((Test-PortOccupied 8000) -or (Test-PortOccupied 5173)) { throw "Required local ports occupied; do not stop unrelated processes." }
# Do not use real credentials, inherited settings or an existing DB.
Get-ChildItem Env: | Where-Object { $_.Name -match '^(LLM_|JEV_|OPENAI_|DEEPSEEK_|VITE_API_BASE_URL$|EDEN_DATABASE_PATH$)' } |
    ForEach-Object { Remove-Item -LiteralPath ("Env:" + $_.Name) }
$env:JEV_ENABLED = "false"
$env:EDEN_BUDGET_ENABLED = "false"
$env:VITE_USE_LOCAL_API = "true"
$runDir = Join-Path ([System.IO.Path]::GetTempPath()) ("eden-u12-smoke-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $runDir | Out-Null
$env:EDEN_DATABASE_PATH = Join-Path $runDir "fixture.db"
New-Item -ItemType Directory -Path ".eden" -Force | Out-Null
Write-Host "LOCAL WINDOWS ACCEPTANCE SHA=$actual TEMP=$runDir"

$ErrorActionPreference = "Stop"
& powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File .\start-eden.ps1 -CheckOnly
if ($LASTEXITCODE -ne 0) { throw "CheckOnly failed." }
Write-Host "PASS CheckOnly"
. .\scripts\Eden.Processes.ps1
$foreignExecutable = (Get-Process -Id $PID).Path
$foreign = Start-Process -FilePath $foreignExecutable -ArgumentList '-NoLogo -NoProfile -Command "Start-Sleep -Seconds 30"' -PassThru
try {
  Start-Sleep -Milliseconds 250
  $foreignProcess = Get-Process -Id $foreign.Id
  $foreignStatePath = Join-Path (Join-Path $PWD ".eden") "foreign-process-test.json"
  $foreignState = @{
    schemaVersion = 1
    projectRoot = (Get-Location).Path
    processes = @(@{
      service = "foreign-test"
      processId = $foreign.Id
      executablePath = $foreignProcess.Path
      startedAtUtc = $foreignProcess.StartTime.ToUniversalTime().ToString("o")
      startedAtFileTimeUtc = $foreignProcess.StartTime.ToUniversalTime().ToFileTimeUtc()
      commandFragments = @("this-fragment-is-not-part-of-the-foreign-command")
    })
  }
  $foreignState | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $foreignStatePath -Encoding UTF8
  if (-not (Stop-EdenProcessState -StatePath $foreignStatePath -Quiet)) { throw "Foreign process identity check failed." }
  if (-not (Get-Process -Id $foreign.Id -ErrorAction SilentlyContinue)) { throw "Stop helper terminated a foreign process." }
  Write-Host "PASS foreign process identity"
}
finally {
  Stop-Process -Id $foreign.Id -Force -ErrorAction SilentlyContinue
  Remove-Item -LiteralPath $foreignStatePath -Force -ErrorAction SilentlyContinue
}

$ErrorActionPreference = "Stop"
try {
  & .\start-eden.ps1 -NoBrowser
  $health = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/health" -TimeoutSec 10
  if ($health.status -ne "ok") { throw "Local API health check failed." }
  $page = Invoke-WebRequest -Uri "http://127.0.0.1:5173/" -UseBasicParsing -TimeoutSec 10
  if ($page.StatusCode -ne 200) { throw "Local web page check failed." }
  if ((Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/sessions").sessions.Count -ne 0) { throw "Isolated database is not empty." }
  Write-Host "PASS isolated startup"

  $world = @{
    id = "windows-u12-local-world"
    title = "Windows 持久化测试世界"
    tagline = "测试本地存档。"
    premise = "用于验证 SQLite 存档。"
    setting = "本机测试环境。"
    protagonist_name = "莉雅"
    protagonist_role = "引路人"
    opening_narration = "测试开始。"
    opening_line = "你准备好了吗？"
    choices = @(@{ id = "observe"; label = "观察"; intent = "observe" })
  }
  $opening = @{
    chapter = "测试序章"
    narration = "测试场景。"
    speaker_name = "莉雅"
    speaker_role = "引路人"
    dialogue = "开始测试。"
    choices = @(@{ id = "look"; label = "查看"; intent = "observe" })
  }
  $created = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/sessions" -Method Post -ContentType "application/json" -Body (@{ world = $world; opening_turn = $opening; title = "Windows 存档测试" } | ConvertTo-Json -Depth 10)
  $sessionId = $created.session_id
  if (-not $sessionId) { throw "Session creation did not return an ID." }

  $turn = Invoke-RestMethod -Uri ("http://127.0.0.1:8000/api/sessions/" + $sessionId + "/turns") -Method Post -ContentType "application/json" -Body (@{ player_action = "仔细观察周围"; request_id = "windows-u12-local-turn-1" } | ConvertTo-Json)
  if ($turn.turn_index -ne 1) { throw "Session turn was not persisted." }
  Write-Host "PASS SQLite autosave"

  $backupPath = Join-Path $runDir "fixture-backup.sqlite3"
  Invoke-WebRequest -Uri "http://127.0.0.1:8000/api/system/backup" -OutFile $backupPath -TimeoutSec 20
  if ((Get-Item $backupPath).Length -le 0) { throw "Database backup was empty." }
  Invoke-RestMethod -Uri ("http://127.0.0.1:8000/api/sessions/" + $sessionId) -Method Delete | Out-Null
  if ((Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/sessions").sessions.Count -ne 0) { throw "Save deletion before restore failed." }
  $restoredBackup = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/system/restore" -Method Post -ContentType "application/vnd.sqlite3" -InFile $backupPath -TimeoutSec 20
  if (-not $restoredBackup.restored -or $restoredBackup.session_count -ne 1) { throw "Database backup restore did not restore the save." }
  Remove-Item -LiteralPath $backupPath -Force

  & .\stop-eden.ps1
  & .\start-eden.ps1 -NoBrowser

  $restored = Invoke-RestMethod -Uri ("http://127.0.0.1:8000/api/sessions/" + $sessionId) -TimeoutSec 10
  if ($restored.turn_count -ne 1) { throw "Saved turn count was not restored after restart." }
  if ($restored.history.Count -ne 1) { throw "Saved action history was not restored after restart." }
  if ($restored.world.title -ne "Windows 持久化测试世界") { throw "Saved world data was not restored after restart." }
  Write-Host "PASS backup restore and restart"

  $turnUri = "http://127.0.0.1:8000/api/sessions/" + $sessionId + "/turns"
  $duplicate = Invoke-WebRequest -Uri $turnUri -Method Post -ContentType "application/json" -Body (@{ player_action = "仔细观察周围"; request_id = "windows-u12-local-turn-1" } | ConvertTo-Json) -SkipHttpErrorCheck -TimeoutSec 20
  if ($duplicate.StatusCode -ne 409) { throw "Committed request was not deduplicated after restore and restart." }
  $duplicateDetail = ($duplicate.Content | ConvertFrom-Json).detail
  if ($duplicateDetail.code -ne "request_already_committed" -or $duplicateDetail.turn_index -ne 1 -or -not $duplicateDetail.reload_required) { throw "Duplicate request response contract changed." }
  $conflict = Invoke-WebRequest -Uri $turnUri -Method Post -ContentType "application/json" -Body (@{ player_action = "不同的行动"; request_id = "windows-u12-local-turn-1" } | ConvertTo-Json) -SkipHttpErrorCheck -TimeoutSec 20
  if ($conflict.StatusCode -ne 409 -or ($conflict.Content | ConvertFrom-Json).detail.code -ne "idempotency_conflict") { throw "Conflicting request identity was not rejected." }
  $afterRetry = Invoke-RestMethod -Uri ("http://127.0.0.1:8000/api/sessions/" + $sessionId) -TimeoutSec 10
  if ($afterRetry.turn_count -ne 1 -or $afterRetry.history.Count -ne 1) { throw "Duplicate or conflict changed the restored save." }
  $next = Invoke-RestMethod -Uri $turnUri -Method Post -ContentType "application/json" -Body (@{ player_action = "继续探索"; request_id = "windows-u12-local-turn-2" } | ConvertTo-Json) -TimeoutSec 20
  if ($next.turn_index -ne 2) { throw "A new request could not continue the restored game." }
  $continued = Invoke-RestMethod -Uri ("http://127.0.0.1:8000/api/sessions/" + $sessionId) -TimeoutSec 10
  if ($continued.turn_count -ne 2 -or $continued.history.Count -ne 2) { throw "Continued save history is inconsistent." }
  Write-Host "PASS request idempotency and continued play"
}
finally {
  & .\stop-eden.ps1
}

function Test-EdenPortOpen([int]$Port) {
  $client = New-Object System.Net.Sockets.TcpClient
  try {
    $client.Connect("127.0.0.1", $Port)
    return $true
  }
  catch [System.Net.Sockets.SocketException] {
    return $false
  }
  finally {
    $client.Close()
  }
}

if (Test-EdenPortOpen 8000) { throw "API port 8000 is still listening after stop-eden.ps1." }
if (Test-EdenPortOpen 5173) { throw "Web port 5173 is still listening after stop-eden.ps1." }

if ((git status --porcelain --untracked-files=no)) { throw 'Tracked files changed during acceptance.' }
Write-Host 'PASS shutdown, ports released and tracked worktree unchanged'
