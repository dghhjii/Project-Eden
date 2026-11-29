
[CmdletBinding()]
param(
    [switch]$NoBrowser,
    [switch]$CheckOnly
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$projectRoot = [System.IO.Path]::GetFullPath($PSScriptRoot)
$stateDirectory = Join-Path $projectRoot ".eden"
$logDirectory = Join-Path $stateDirectory "logs"
$statePath = Join-Path $stateDirectory "processes.json"
$commonScript = Join-Path $projectRoot "scripts\Eden.Processes.ps1"

if (-not (Test-Path -LiteralPath $commonScript)) { throw "缺少进程管理脚本：scripts\Eden.Processes.ps1" }
. $commonScript

function Write-Step {
    param([string]$Message)
    Write-Host ""
    Write-Host ("[Eden] " + $Message) -ForegroundColor Cyan
}

function Get-ExecutablePath {
    param([string[]]$Names)
    foreach ($name in $Names) {
        $command = Get-Command -Name $name -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($command -and $command.Source) { return [string]$command.Source }
    }
    return $null
}

function Test-PortListening {
    param([int]$Port)
    $netCommand = Get-Command Get-NetTCPConnection -ErrorAction SilentlyContinue
    if ($netCommand) {
        try {
            $listeners = Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue
            if ($listeners) { return $true }
        } catch {}
    }

    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $async = $client.BeginConnect("127.0.0.1", $Port, $null, $null)
        if (-not $async.AsyncWaitHandle.WaitOne(300)) { return $false }
        $client.EndConnect($async)
        return $true
    } catch {
        return $false
    } finally {
        $client.Close()
    }
}

function Wait-ForHttp {
    param(
        [Parameter(Mandatory = $true)][string]$Url,
        [int]$TimeoutSeconds = 35,
        [switch]$ExpectJson
    )
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    do {
        try {
            if ($ExpectJson) {
                $result = Invoke-RestMethod -Uri $Url -Method Get -TimeoutSec 2
                if ($result.status -eq "ok") { return $true }
            } else {
                $result = Invoke-WebRequest -Uri $Url -Method Get -UseBasicParsing -TimeoutSec 2
                if ($result.StatusCode -ge 200 -and $result.StatusCode -lt 400) { return $true }
            }
        } catch {}
        Start-Sleep -Milliseconds 500
    } while ((Get-Date) -lt $deadline)
    return $false
}

function Test-DotEnvValue {
    param([string]$Content, [string]$Key)
    $pattern = "(?m)^\s*" + [regex]::Escape($Key) + "\s*=\s*(.*?)\s*$"
    $match = [regex]::Match($Content, $pattern)
    if (-not $match.Success) { return $false }
    $value = $match.Groups[1].Value.Trim().Trim('"').Trim("'")
    return -not [string]::IsNullOrWhiteSpace($value)
}

function New-EdenProcessRecord {
    param(
        [System.Diagnostics.Process]$Process,
        [string]$Service,
        [string]$ExecutablePath,
        [string[]]$CommandFragments,
        [int]$Port,
        [string]$StdoutPath,
        [string]$StderrPath
    )
    $startedAt = [DateTime]::UtcNow
    try { $startedAt = $Process.StartTime.ToUniversalTime() } catch {}
    return [pscustomobject]@{
        service = $Service
        processId = $Process.Id
        executablePath = [System.IO.Path]::GetFullPath($ExecutablePath)
        startedAtUtc = $startedAt.ToString("o")
        startedAtFileTimeUtc = [long]$startedAt.ToFileTimeUtc()
        commandFragments = @($CommandFragments)
        port = $Port
        stdoutLog = $StdoutPath
        stderrLog = $StderrPath
    }
}

function Show-RecentLog {
    param([string]$Path)
    if (Test-Path -LiteralPath $Path) {
        Write-Host ""
        Write-Host ("最近日志：" + $Path) -ForegroundColor Yellow
        Get-Content -LiteralPath $Path -Tail 25 -ErrorAction SilentlyContinue
    }
}

try {
    New-Item -ItemType Directory -Path $logDirectory -Force | Out-Null

    if (Test-Path -LiteralPath $statePath) {
        try {
            $existingState = Get-Content -LiteralPath $statePath -Raw -Encoding UTF8 | ConvertFrom-Json
        } catch {
            throw "Eden 上次启动记录无法读取。为避免误结束其他程序，请先检查 .eden\processes.json。"
        }

        $activeRecords = @()
        foreach ($record in @($existingState.processes)) {
            if (Get-EdenOwnedProcess -Record $record) { $activeRecords += $record }
        }

        if ($activeRecords.Count -eq 2) {
            $apiReady = Wait-ForHttp -Url "http://127.0.0.1:8000/api/health" -TimeoutSeconds 2 -ExpectJson
            $webReady = Wait-ForHttp -Url "http://127.0.0.1:5173/" -TimeoutSeconds 2
            if ($apiReady -and $webReady) {
                Write-Host "Project Eden 已经在运行，将打开浏览器。" -ForegroundColor Green
                if (-not $NoBrowser) { Start-Process "http://127.0.0.1:5173/" }
                return
            }
            throw "检测到 Eden 进程仍在运行，但服务健康检查未通过。请先运行 stop-eden.bat，再重新启动。"
        } elseif ($activeRecords.Count -gt 0) {
            throw "检测到上次启动的 Eden 服务没有完整退出。请先运行 stop-eden.bat，再重新启动。"
        } else {
            Remove-Item -LiteralPath $statePath -Force -ErrorAction SilentlyContinue
        }
    }

    foreach ($port in @(8000, 5173)) {
        if (Test-PortListening -Port $port) {
            throw ("本机端口 {0} 已被其他程序占用。Eden 不会自动结束未知进程；请关闭占用程序后重试。" -f $port)
        }
    }

    Write-Step "检查 Windows 运行环境"
    $pythonCommand = $null
    $pythonPrefix = @()
    $pythonLauncher = Get-ExecutablePath -Names @("py.exe")
    if ($pythonLauncher) {
        $pythonVersionOutput = & $pythonLauncher -3.12 --version 2>&1
        if ($LASTEXITCODE -eq 0) {
            $pythonCommand = $pythonLauncher
            $pythonPrefix = @("-3.12")
        }
    }

    if (-not $pythonCommand) {
        $pythonCommand = Get-ExecutablePath -Names @("python.exe", "python")
        if (-not $pythonCommand) { throw "没有找到 Python。请安装 Python 3.12 或更高版本，并勾选加入 PATH。" }
        $pythonVersionOutput = & $pythonCommand --version 2>&1
    }

    if ([string]$pythonVersionOutput -notmatch "Python\s+(\d+)\.(\d+)") {
        throw "无法识别 Python 版本。请安装 Python 3.12 或更高版本。"
    }
    $pythonMajor = [int]$Matches[1]
    $pythonMinor = [int]$Matches[2]
    if (($pythonMajor -lt 3) -or ($pythonMajor -eq 3 -and $pythonMinor -lt 12)) {
        throw ("当前 Python 版本为 {0}，Project Eden 要求 Python 3.12 或更高版本。" -f $pythonVersionOutput)
    }
    Write-Host ("Python 检查通过：{0}" -f $pythonVersionOutput)

    $nodeExecutable = Get-ExecutablePath -Names @("node.exe", "node")
    if (-not $nodeExecutable) { throw "没有找到 Node.js。请安装 Node.js 20 或更高版本（推荐 22 LTS），并加入 PATH。" }
    $nodeVersionOutput = & $nodeExecutable --version 2>&1
    if ([string]$nodeVersionOutput -notmatch "v?(\d+)\.(\d+)") { throw "无法识别 Node.js 版本。" }
    if ([int]$Matches[1] -lt 20) { throw ("当前 Node.js 版本为 {0}，Project Eden 要求 Node.js 20 或更高版本。" -f $nodeVersionOutput) }
    Write-Host ("Node.js 检查通过：{0}" -f $nodeVersionOutput)

    $npmCommand = Get-ExecutablePath -Names @("npm.cmd", "npm")
    if (-not $npmCommand) { throw "没有找到 npm。请重新安装 Node.js 20 或更高版本。" }
    $npmVersionOutput = & $npmCommand --version 2>&1
    if ($LASTEXITCODE -ne 0) { throw "npm 无法正常运行，请检查 Node.js 安装。" }
    Write-Host ("npm 检查通过：{0}" -f $npmVersionOutput)

    $envPath = Join-Path $projectRoot ".env"
    $envExamplePath = Join-Path $projectRoot ".env.example"
    if (-not (Test-Path -LiteralPath $envPath)) {
        if (-not (Test-Path -LiteralPath $envExamplePath)) { throw "缺少 .env.example，无法创建本地模型配置文件。" }
        Copy-Item -LiteralPath $envExamplePath -Destination $envPath
        Write-Host "已从 .env.example 创建本机 .env 配置文件。"
    }

    $envContent = Get-Content -LiteralPath $envPath -Raw -Encoding UTF8
    $modelConfigured = (Test-DotEnvValue -Content $envContent -Key "LLM_BASE_URL") -and
        (Test-DotEnvValue -Content $envContent -Key "LLM_API_KEY") -and
        (Test-DotEnvValue -Content $envContent -Key "LLM_MODEL")
    if (-not $modelConfigured) {
        Write-Warning "尚未完整配置模型 API。Eden 仍可使用本地演示剧情；填写仓库根目录 .env 后即可启用真实模型。请勿将 API Key 提交到 Git。"
    }

    if ($CheckOnly) {
        Write-Host "环境检查完成。没有安装依赖，也没有启动服务。" -ForegroundColor Green
        return
    }

    Write-Step "准备 Python 后端环境"
    $venvDirectory = Join-Path $projectRoot ".venv"
    $venvPython = Join-Path $venvDirectory "Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $venvPython)) {
        Write-Host "首次运行：正在创建 Python 虚拟环境……"
        $venvArguments = @()
        $venvArguments += $pythonPrefix
        $venvArguments += @("-m", "venv", $venvDirectory)
        & $pythonCommand @venvArguments
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $venvPython)) {
            throw "创建 Python 虚拟环境失败。请检查 Python 安装和目录权限。"
        }
    }

    $requirementsPath = Join-Path $projectRoot "apps\api\requirements.txt"
    $requirementsMarker = Join-Path $stateDirectory "api-requirements.sha256"
    $requirementsHash = (Get-FileHash -LiteralPath $requirementsPath -Algorithm SHA256).Hash
    $installedRequirementsHash = ""
    if (Test-Path -LiteralPath $requirementsMarker) { $installedRequirementsHash = (Get-Content -LiteralPath $requirementsMarker -Raw).Trim() }

    if ($installedRequirementsHash -ne $requirementsHash) {
        Write-Host "正在检查并安装 Python 依赖，首次运行可能需要几分钟……"
        & $venvPython -m pip install --disable-pip-version-check -r $requirementsPath
        if ($LASTEXITCODE -ne 0) { throw "Python 依赖安装失败。请检查网络连接后重新运行 start-eden.bat。" }
        Set-Content -LiteralPath $requirementsMarker -Value $requirementsHash -Encoding ASCII
    } else {
        Write-Host "Python 依赖无需更新。"
    }

    Write-Step "准备浏览器前端"
    $webDirectory = Join-Path $projectRoot "apps\web"
    $packagePath = Join-Path $webDirectory "package.json"
    $nodeModules = Join-Path $webDirectory "node_modules"
    $viteCli = Join-Path $nodeModules "vite\bin\vite.js"
    $webMarker = Join-Path $stateDirectory "web-dependencies.sha256"
    $dependencyInputs = @((Get-FileHash -LiteralPath $packagePath -Algorithm SHA256).Hash)
    $packageLock = Join-Path $webDirectory "package-lock.json"
    if (Test-Path -LiteralPath $packageLock) { $dependencyInputs += (Get-FileHash -LiteralPath $packageLock -Algorithm SHA256).Hash }
    $dependencyHash = [string]::Join(":", $dependencyInputs)
    $installedDependencyHash = ""
    if (Test-Path -LiteralPath $webMarker) { $installedDependencyHash = (Get-Content -LiteralPath $webMarker -Raw).Trim() }

    if (-not (Test-Path -LiteralPath $nodeModules) -or -not (Test-Path -LiteralPath $viteCli) -or $installedDependencyHash -ne $dependencyHash) {
        Write-Host "正在安装前端依赖，首次运行可能需要几分钟……"
        Push-Location $webDirectory
        try {
            & $npmCommand install --no-audit --no-fund
            if ($LASTEXITCODE -ne 0) { throw "前端依赖安装失败。请检查 npm 配置和网络连接。" }
        } finally {
            Pop-Location
        }

        if (-not (Test-Path -LiteralPath $viteCli)) { throw "前端依赖安装结束，但没有找到 Vite 启动文件。" }
        $dependencyInputs = @((Get-FileHash -LiteralPath $packagePath -Algorithm SHA256).Hash)
        if (Test-Path -LiteralPath $packageLock) { $dependencyInputs += (Get-FileHash -LiteralPath $packageLock -Algorithm SHA256).Hash }
        $dependencyHash = [string]::Join(":", $dependencyInputs)
        Set-Content -LiteralPath $webMarker -Value $dependencyHash -Encoding ASCII
    } else {
        Write-Host "前端依赖无需更新。"
    }

    Write-Step "启动本机 API 服务"
    $apiStdout = Join-Path $logDirectory "api.stdout.log"
    $apiStderr = Join-Path $logDirectory "api.stderr.log"
    Remove-Item -LiteralPath $apiStdout, $apiStderr -Force -ErrorAction SilentlyContinue
    $apiDirectory = Join-Path $projectRoot "apps\api"
    $apiArguments = '-m uvicorn app.main:app --app-dir "' + $apiDirectory + '" --host 127.0.0.1 --port 8000'
    $apiProcess = Start-Process -FilePath $venvPython -ArgumentList $apiArguments -WorkingDirectory $projectRoot -WindowStyle Hidden -RedirectStandardOutput $apiStdout -RedirectStandardError $apiStderr -PassThru

    $processRecords = @()
    $processRecords += New-EdenProcessRecord -Process $apiProcess -Service "api" -ExecutablePath $venvPython -CommandFragments @("uvicorn", "app.main:app", "--app-dir", $apiDirectory, "--host", "127.0.0.1", "--port", "8000") -Port 8000 -StdoutPath $apiStdout -StderrPath $apiStderr
    Write-EdenProcessState -StatePath $statePath -ProjectRoot $projectRoot -Processes $processRecords

    if (-not (Wait-ForHttp -Url "http://127.0.0.1:8000/api/health" -TimeoutSeconds 35 -ExpectJson)) {
        Show-RecentLog -Path $apiStderr
        Show-RecentLog -Path $apiStdout
        throw "本机 API 服务未能在规定时间内启动。"
    }
    Write-Host "本机 API 已就绪：http://127.0.0.1:8000"

    Write-Step "启动中文游戏界面"
    $webStdout = Join-Path $logDirectory "web.stdout.log"
    $webStderr = Join-Path $logDirectory "web.stderr.log"
    Remove-Item -LiteralPath $webStdout, $webStderr -Force -ErrorAction SilentlyContinue
    $webArguments = '"' + $viteCli + '" --host 127.0.0.1 --port 5173 --strictPort'
    $webProcess = Start-Process -FilePath $nodeExecutable -ArgumentList $webArguments -WorkingDirectory $webDirectory -WindowStyle Hidden -RedirectStandardOutput $webStdout -RedirectStandardError $webStderr -PassThru

    $processRecords += New-EdenProcessRecord -Process $webProcess -Service "web" -ExecutablePath $nodeExecutable -CommandFragments @("vite\bin\vite.js", "--host", "127.0.0.1", "--port", "5173", "--strictPort") -Port 5173 -StdoutPath $webStdout -StderrPath $webStderr
    Write-EdenProcessState -StatePath $statePath -ProjectRoot $projectRoot -Processes $processRecords

    if (-not (Wait-ForHttp -Url "http://127.0.0.1:5173/" -TimeoutSeconds 35)) {
        Show-RecentLog -Path $webStderr
        Show-RecentLog -Path $webStdout
        throw "浏览器前端未能在规定时间内启动。"
    }

    Write-Host ""
    Write-Host "Project Eden 已启动。" -ForegroundColor Green
    Write-Host "游戏地址：http://127.0.0.1:5173/" -ForegroundColor Green
    Write-Host ("日志目录：" + $logDirectory)
    Write-Host "停止服务：双击 stop-eden.bat"
    if (-not $NoBrowser) { Start-Process "http://127.0.0.1:5173/" }
}
catch {
    Write-Host ""
    Write-Host ("Project Eden 启动失败：" + $_.Exception.Message) -ForegroundColor Red
    if (Test-Path -LiteralPath $statePath) { [void](Stop-EdenProcessState -StatePath $statePath -Quiet) }
    exit 1
}
