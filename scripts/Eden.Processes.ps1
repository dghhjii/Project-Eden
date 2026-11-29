
function Get-EdenOwnedProcess {
    param([Parameter(Mandatory = $true)][object]$Record)

    $processId = 0
    if (-not [int]::TryParse([string]$Record.processId, [ref]$processId) -or $processId -le 0) { return $null }

    $snapshot = Get-CimInstance -ClassName Win32_Process -Filter ("ProcessId = {0}" -f $processId) -ErrorAction SilentlyContinue
    if (-not $snapshot -or [string]::IsNullOrWhiteSpace([string]$snapshot.ExecutablePath)) { return $null }

    try {
        $actualExecutable = [System.IO.Path]::GetFullPath([string]$snapshot.ExecutablePath)
        $expectedExecutable = [System.IO.Path]::GetFullPath([string]$Record.executablePath)
    } catch { return $null }

    if (-not [string]::Equals($actualExecutable, $expectedExecutable, [System.StringComparison]::OrdinalIgnoreCase)) { return $null }

    $commandLine = [string]$snapshot.CommandLine
    foreach ($fragment in @($Record.commandFragments)) {
        if (-not [string]::IsNullOrWhiteSpace([string]$fragment) -and
            $commandLine.IndexOf([string]$fragment, [System.StringComparison]::OrdinalIgnoreCase) -lt 0) {
            return $null
        }
    }

    try {
        $actualStart = [System.Management.ManagementDateTimeConverter]::ToDateTime([string]$snapshot.CreationDate).ToUniversalTime()
        $expectedStart = [System.DateTimeOffset]::Parse([string]$Record.startedAtUtc).UtcDateTime
        if ([Math]::Abs(($actualStart - $expectedStart).TotalSeconds) -gt 30) { return $null }
    } catch { return $null }

    return $snapshot
}

function Write-EdenProcessState {
    param(
        [Parameter(Mandatory = $true)][string]$StatePath,
        [Parameter(Mandatory = $true)][string]$ProjectRoot,
        [Parameter(Mandatory = $true)][object[]]$Processes
    )

    $stateDirectory = Split-Path -Parent $StatePath
    if (-not (Test-Path -LiteralPath $stateDirectory)) {
        New-Item -ItemType Directory -Path $stateDirectory -Force | Out-Null
    }

    $payload = [ordered]@{
        schemaVersion = 1
        projectRoot = $ProjectRoot
        updatedAtUtc = [DateTime]::UtcNow.ToString("o")
        processes = @($Processes)
    }

    $temporaryPath = $StatePath + ".tmp"
    $json = ConvertTo-Json -InputObject $payload -Depth 8
    $encoding = New-Object System.Text.UTF8Encoding -ArgumentList $false
    [System.IO.File]::WriteAllText($temporaryPath, $json, $encoding)
    Move-Item -LiteralPath $temporaryPath -Destination $StatePath -Force
}

function Stop-EdenProcessState {
    param(
        [Parameter(Mandatory = $true)][string]$StatePath,
        [switch]$Quiet
    )

    if (-not (Test-Path -LiteralPath $StatePath)) {
        if (-not $Quiet) { Write-Host "没有找到 Eden 进程记录；不会按端口或进程名称强制结束其他程序。" -ForegroundColor Yellow }
        return $true
    }

    try {
        $state = Get-Content -LiteralPath $StatePath -Raw -Encoding UTF8 | ConvertFrom-Json
    } catch {
        if (-not $Quiet) { Write-Warning "Eden 进程记录无法读取。为避免误结束其他程序，未执行强制终止。" }
        return $false
    }

    $allStopped = $true
    foreach ($record in @($state.processes)) {
        $snapshot = Get-EdenOwnedProcess -Record $record
        if (-not $snapshot) {
            if (-not $Quiet) {
                Write-Host ("跳过 PID {0}：进程身份与 Eden 启动记录不匹配，可能已经退出或 PID 已被系统复用。" -f $record.processId) -ForegroundColor Yellow
            }
            continue
        }

        try {
            Stop-Process -Id ([int]$record.processId) -Force -ErrorAction Stop
            $deadline = (Get-Date).AddSeconds(8)
            do {
                Start-Sleep -Milliseconds 250
                $stillRunning = Get-Process -Id ([int]$record.processId) -ErrorAction SilentlyContinue
            } while ($stillRunning -and (Get-Date) -lt $deadline)

            if ($stillRunning) {
                $allStopped = $false
                if (-not $Quiet) { Write-Warning ("无法确认服务 {0}（PID {1}）已经停止。再次运行 stop-eden.bat 可以重试。" -f $record.service, $record.processId) }
            } elseif (-not $Quiet) {
                Write-Host ("已停止 {0} 服务（PID {1}）。" -f $record.service, $record.processId) -ForegroundColor Green
            }
        } catch {
            $allStopped = $false
            if (-not $Quiet) { Write-Warning ("停止 PID {0} 失败：{1}" -f $record.processId, $_.Exception.Message) }
        }
    }

    if ($allStopped) { Remove-Item -LiteralPath $StatePath -Force -ErrorAction SilentlyContinue }
    return $allStopped
}
