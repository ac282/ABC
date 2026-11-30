# Compatibility entry point.
# The one-click launcher is 启动系统.bat; shared logic lives in start.ps1.
& (Join-Path $PSScriptRoot 'start.ps1') @args
exit $LASTEXITCODE
