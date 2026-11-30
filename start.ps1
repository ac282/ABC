param(
    [switch]$Dev,
    [switch]$NoBrowser
)

$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot
Set-Location $Root
$Url = 'http://127.0.0.1:8765'
$HealthUrl = $Url + '/api/health'
$Port = 8765

function Test-AxisService {
    try {
        $response = Invoke-RestMethod -Uri $HealthUrl -TimeoutSec 2
        return ($response.service -eq 'axis-a6')
    } catch {
        return $false
    }
}

function Test-PortInUse {
    try {
        $listener = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction Stop | Select-Object -First 1
        return [bool]$listener
    } catch {
        return $false
    }
}

function Open-Console {
    if (-not $NoBrowser) {
        try { Start-Process $Url | Out-Null } catch { }
    }
}

if (Test-AxisService) {
    Write-Host ''
    Write-Host 'AXIS A6 控制台已经在运行。' -ForegroundColor Green
    Write-Host ('访问地址: ' + $Url)
    Open-Console
    Start-Sleep -Seconds 1
    exit 0
}

if (Test-PortInUse) {
    Write-Host ''
    Write-Host '端口 8765 已被其他程序占用，无法启动控制服务。' -ForegroundColor Red
    Write-Host '请关闭占用该端口的程序，或修改启动脚本中的端口配置。'
    Write-Host ''
    Read-Host '按 Enter 退出'
    exit 1
}

$VenvPython = Join-Path $Root '.venv\Scripts\python.exe'
$Python = $null

if (Test-Path $VenvPython) {
    $Python = $VenvPython
} else {
    foreach ($candidate in @('python', 'py')) {
        $cmd = Get-Command $candidate -ErrorAction SilentlyContinue
        if ($cmd) {
            $Python = $cmd.Source
            break
        }
    }
}

if (-not $Python) {
    Write-Host ''
    Write-Host '未找到 Python。请安装 Python 3.11 或更新版本。' -ForegroundColor Red
    Write-Host '安装后重新运行此启动器。'
    Read-Host '按 Enter 退出'
    exit 1
}

if (-not (Test-Path $VenvPython)) {
    Write-Host '首次运行：创建 Python 虚拟环境...' -ForegroundColor Yellow
    & $Python -m venv .venv
    if ($LASTEXITCODE -ne 0) {
        Write-Host '创建虚拟环境失败。' -ForegroundColor Red
        Read-Host '按 Enter 退出'
        exit 1
    }
    $Python = $VenvPython
}

& $Python -c "import fastapi, uvicorn, serial" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host '安装 Python 依赖...' -ForegroundColor Yellow
    & $Python -m pip install --disable-pip-version-check -r requirements.txt
    if ($LASTEXITCODE -ne 0) {
        Write-Host '依赖安装失败，请检查网络后重试。' -ForegroundColor Red
        Read-Host '按 Enter 退出'
        exit 1
    }
}

$Node = Get-Command node -ErrorAction SilentlyContinue
$Npm = Get-Command npm -ErrorAction SilentlyContinue

if ($Dev) {
    if (-not $Node -or -not $Npm) {
        Write-Host '开发模式需要 Node.js 20+ 与 npm。' -ForegroundColor Red
        Read-Host '按 Enter 退出'
        exit 1
    }
    if (-not (Test-Path (Join-Path $Root 'web\node_modules'))) {
        Push-Location (Join-Path $Root 'web')
        npm install
        Pop-Location
    }
    Write-Host ''
    Write-Host 'AXIS A6 - 开发模式' -ForegroundColor Green
    Write-Host '后端: http://127.0.0.1:8765'
    Write-Host '前端: http://127.0.0.1:5173'
    Write-Host '按 Ctrl+C 停止。'
    Write-Host ''
    $backend = Start-Process -FilePath $Python -ArgumentList @('-m','uvicorn','server.main:app','--host','127.0.0.1','--port','8765') -WorkingDirectory $Root -PassThru -NoNewWindow
    try {
        if (-not $NoBrowser) { Start-Process 'http://127.0.0.1:5173' }
        Push-Location (Join-Path $Root 'web')
        npm run dev
    } finally {
        Pop-Location
        if (-not $backend.HasExited) { Stop-Process -Id $backend.Id -Force -ErrorAction SilentlyContinue }
    }
    exit 0
}

$DistIndex = Join-Path $Root 'web\dist\index.html'
if (-not (Test-Path $DistIndex) -or -not (Test-Path (Join-Path $Root 'web\node_modules'))) {
    if (-not $Node -or -not $Npm) {
        Write-Host '前端尚未构建，构建需要 Node.js 与 npm。' -ForegroundColor Red
        Read-Host '按 Enter 退出'
        exit 1
    }
    Write-Host '构建前端...' -ForegroundColor Yellow
    Push-Location (Join-Path $Root 'web')
    if (-not (Test-Path 'node_modules')) { npm install }
    npm run build
    Pop-Location
}

if (-not $NoBrowser) {
    Start-Job -ScriptBlock {
        param($Health, $Url)
        for ($i = 0; $i -lt 30; $i++) {
            Start-Sleep -Milliseconds 400
            try {
                $r = Invoke-RestMethod -Uri $Health -TimeoutSec 1
                if ($r.service -eq 'axis-a6') {
                    Start-Process $Url
                    break
                }
            } catch { }
        }
    } -ArgumentList $HealthUrl, $Url | Out-Null
}

Write-Host ''
Write-Host 'AXIS A6 - 机械臂操控系统' -ForegroundColor Green
Write-Host ('控制台: ' + $Url)
Write-Host '默认只读监听 COM10，不会自动发送运动指令。'
Write-Host '按 Ctrl+C 停止服务。'
Write-Host ''

& $Python -m uvicorn server.main:app --host 127.0.0.1 --port 8765
