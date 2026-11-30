# AXIS A6 -- bring the whole control stack up after a reboot / logon.
#
# Safe to run repeatedly: every component is started only when it is missing.
# The XiaoZhi MCP endpoint is read from ...xiaozhi_mcp_url, so no token has to
# be pasted again; update that file if the endpoint is regenerated.
param(
    [switch]$Force
)

$ErrorActionPreference = 'SilentlyContinue'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $Root
$Python = Join-Path $Root '.venv\Scripts\python.exe'
$LogFile = Join-Path $Root 'logs\autostart.log'

function Write-Log([string]$Message) {
    $line = (Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + '  ' + $Message
    Add-Content -LiteralPath $LogFile -Value $line -Encoding UTF8
}

function Test-Port([int]$Port) {
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $client.Connect('127.0.0.1', $Port)
        return $true
    } catch {
        return $false
    } finally {
        $client.Close()
    }
}

function Test-Health([int]$Port) {
    try {
        Invoke-RestMethod -Uri ("http://127.0.0.1:$Port/api/health") -TimeoutSec 2 | Out-Null
        return $true
    } catch {
        return $false
    }
}

function Get-PythonCommands {
    @(Get-CimInstance Win32_Process -Filter "Name='python.exe'" | ForEach-Object { $_.CommandLine })
}

function Start-Hidden([string]$Name, [string[]]$Arguments) {
    $out = Join-Path $Root ("logs\" + $Name + ".out.log")
    $err = Join-Path $Root ("logs\" + $Name + ".err.log")
    Start-Process -FilePath $Python -ArgumentList $Arguments -WorkingDirectory $Root -WindowStyle Hidden -RedirectStandardOutput $out -RedirectStandardError $err | Out-Null
    Write-Log ("started " + $Name)
    Start-Sleep -Milliseconds 700
}

Write-Log '--- autostart begin ---'

if (-not (Test-Path -LiteralPath $Python)) {
    Write-Log ('ERROR: missing python ' + $Python)
    exit 1
}
if (-not (Test-Path -LiteralPath (Join-Path $Root '.xiaozhi_mcp_url'))) {
    Write-Log 'WARNING: .xiaozhi_mcp_url is missing -- the voice bridge cannot connect'
}

$env:AXIS_NO_AUTO_CONNECT = '1'
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'

if ($Force -or -not (Test-Health 8765)) {
    Start-Hidden 'arm1' @('-m', 'uvicorn', 'server.main:app', '--host', '127.0.0.1', '--port', '8765')
} else {
    Write-Log 'arm1 already up'
}

if ($Force -or -not (Test-Health 8766)) {
    $env:AXIS_CAMERA_URL = 'http://127.0.0.1:8102/snapshot'
    $env:AXIS_DATA_DIR = (Join-Path $Root 'data_arm2')
    Start-Hidden 'arm2' @('-m', 'uvicorn', 'server.main:app', '--host', '127.0.0.1', '--port', '8766')
    Remove-Item Env:AXIS_CAMERA_URL -ErrorAction SilentlyContinue
    Remove-Item Env:AXIS_DATA_DIR -ErrorAction SilentlyContinue
} else {
    Write-Log 'arm2 already up'
}

# The system supervisor owns the long-running parts: it restarts arm services,
# re-attaches arm links, keeps both camera streams alive (serial-pinned) and
# restarts the XiaoZhi bridge if it dies.
$commands = Get-PythonCommands
if ($Force -or -not ($commands -match 'system_supervisor')) {
    Start-Hidden 'supervisor' @('-u', 'scripts\system_supervisor.py')
} else {
    Write-Log 'system supervisor already running'
}

$commands = Get-PythonCommands
if ($Force -or -not ($commands -match 'xiaozhi_arm_bridge')) {
    Start-Hidden 'xiaozhi' @('-u', 'scripts\xiaozhi_arm_bridge.py')
} else {
    Write-Log 'voice bridge already running'
}

# Attach the CH340K arm boards once the services answer.
$deadline = (Get-Date).AddSeconds(60)
while ((Get-Date) -lt $deadline) {
    if ((Test-Health 8765) -and (Test-Health 8766)) { break }
    Start-Sleep -Milliseconds 1000
}

$connect = Join-Path $Root 'scripts\connect_arms.py'
if (Test-Path -LiteralPath $connect) {
    # USB boards can still be enumerating right after logon, so retry a few
    # times until both services report an open link.
    for ($attempt = 1; $attempt -le 3; $attempt++) {
        # Pipe line by line so the child's UTF-8 output stays readable in the log.
        & $Python $connect 2>&1 | ForEach-Object { Add-Content -LiteralPath $LogFile -Value $_ -Encoding UTF8 }
        $open = 0
        foreach ($port in 8765, 8766) {
            try {
                $state = Invoke-RestMethod -Uri ("http://127.0.0.1:$port/api/state") -TimeoutSec 4
                if ($state.connection.open -and $state.connection.port) { $open++ }
            } catch { }
        }
        if ($open -ge 2) { break }
        Write-Log ("arms not both connected yet (attempt " + $attempt + "/3), retrying in 5 s")
        Start-Sleep -Seconds 5
    }
}

Write-Log '--- autostart done ---'
