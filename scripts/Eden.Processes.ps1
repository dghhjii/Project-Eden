
function Get-EdenOwnedProcess {
    param([Parameter(Mandatory = $true)][object]$Record)

    $processId = 0
    if (-not [int]::TryParse([string]$Record.processId, [ref]$processId) -or $processId -le 0) { return $null }

    $process = Get-Process -Id $processId -ErrorAction SilentlyContinue
    if (-not $process) { return $null }
    if ([string]::IsNullOrWhiteSpace([string]$process.Path)) { return $null }

    try {
        $actualExecutable = [System.IO.Path]::GetFullPath([string]$process.Path)
        $expectedExecutable = [System.IO.Path]::GetFullPath([string]$Record.executablePath)
        $actualStartTicks = [long]$process.StartTime.ToUniversalTime().ToFileTimeUtc()

        if ($Record.PSObject.Properties.Name -contains "startedAtFileTimeUtc") {
            $expectedStartTicks = [long]$Record.startedAtFileTimeUtc
        } elseif ($Record.startedAtUtc -is [DateTime]) {
            $expectedStartTicks = [long]$Record.startedAtUtc.ToUniversalTime().ToFileTimeUtc()
        } else {
            $expectedStartTicks = [long]([System.DateTimeOffset]::Parse([string]$Record.startedAtUtc).UtcDateTime.ToFileTimeUtc())
        }
    } catch { return $null }

    if (-not [string]::Equals($actualExecutable, $expectedExecutable, [System.StringComparison]::OrdinalIgnoreCase)) { return $null }
    if ($actualStartTicks -ne $expectedStartTicks) { return $null }

    if ($Record.PSObject.Properties.Name -contains "commandFragments") {
        try {
            $processInfo = Get-CimInstance -ClassName Win32_Process -Filter ("ProcessId = {0}" -f $processId) -ErrorAction Stop
            $commandLine = [string]$processInfo.CommandLine
            if ([string]::IsNullOrWhiteSpace($commandLine)) { return $null }
            foreach ($fragment in @($Record.commandFragments)) {
                if ([string]::IsNullOrWhiteSpace([string]$fragment)) { continue }
                if ($commandLine.IndexOf([string]$fragment, [System.StringComparison]::OrdinalIgnoreCase) -lt 0) {
                    return $null
                }
            }
        } catch {
            # If Windows cannot verify the command line, fail closed and do not stop the process.
            return $null
        }
    }

    return $process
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
    Move-Item -LiteralPath $temporaryPath -Destination $StatePath -Force | Out-Null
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

    if ($state.PSObject.Properties.Name -contains "projectRoot" -and -not [string]::IsNullOrWhiteSpace([string]$state.projectRoot)) {
        try {
            $expectedRoot = [System.IO.Path]::GetFullPath((Split-Path -Parent (Split-Path -Parent $StatePath)))
            $recordedRoot = [System.IO.Path]::GetFullPath([string]$state.projectRoot)
            if (-not [string]::Equals($expectedRoot, $recordedRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
                if (-not $Quiet) { Write-Warning "进程记录所属项目目录与当前目录不一致。为避免误终止其他程序，未执行停止操作。" }
                return $false
            }
        } catch {
            if (-not $Quiet) { Write-Warning "无法核验进程记录所属目录。为避免误终止其他程序，未执行停止操作。" }
            return $false
        }
    }

    $allStopped = $true
    foreach ($record in @($state.processes)) {
        $process = Get-EdenOwnedProcess -Record $record
        if (-not $process) {
            if (-not $Quiet) {
                Write-Host ("跳过 PID {0}：进程已退出，或可执行文件 / 启动时间与 Eden 记录不匹配。为避免误杀其他程序，不执行终止。" -f $record.processId) -ForegroundColor Yellow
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
