@echo off
chcp 65001 >nul
setlocal
rem Use the folder this script lives in -- avoids any non-ASCII path in cmd.
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
cd /d "%ROOT%"

echo [1/6] stopping old processes...
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { $_.CommandLine -like '*uvicorn*' -or $_.CommandLine -like '*openmv_usb_mjpeg*' -or $_.CommandLine -like '*xiaozhi_arm_bridge*' -or $_.CommandLine -like '*camera_watchdog*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
timeout /t 3 /nobreak >nul

echo [2/6] starting arm1 service on 8765...
start "arm1" /d "%ROOT%" cmd /c "set AXIS_NO_AUTO_CONNECT=1&& "%ROOT%\.venv\Scripts\python.exe" -m uvicorn server.main:app --host 127.0.0.1 --port 8765"

echo [3/6] starting arm2 service on 8766...
start "arm2" /d "%ROOT%" cmd /c "set AXIS_NO_AUTO_CONNECT=1&& set AXIS_CAMERA_URL=http://127.0.0.1:8102/snapshot&& set AXIS_DATA_DIR=%ROOT%\data_arm2&& "%ROOT%\.venv\Scripts\python.exe" -m uvicorn server.main:app --host 127.0.0.1 --port 8766"

echo [4/6] starting cameras...
start "cam1" /d "%ROOT%" cmd /c ""%ROOT%\.venv\Scripts\python.exe" -u scripts\openmv_usb_mjpeg.py --port COM19 --http-port 8101"
start "cam2" /d "%ROOT%" cmd /c ""%ROOT%\.venv\Scripts\python.exe" -u scripts\openmv_usb_mjpeg.py --port COM20 --http-port 8102"

echo [5/6] waiting for services...
timeout /t 15 /nobreak >nul

echo connecting both arms...
powershell -NoProfile -Command "foreach ($p in 8765,8766) { $port = if ($p -eq 8765) { 'COM14' } else { 'COM15' }; $b = '{\"port\":\"' + $port + '\",\"baudrate\":115200,\"protocol\":\"micropython\"}'; try { Invoke-RestMethod -Uri (\"http://127.0.0.1:\" + $p + \"/api/device/connect\") -Method Post -ContentType 'application/json' -Body $b -TimeoutSec 30 | Out-Null } catch {} }"

echo [6/6] starting watchdog and voice bridge...
start "watchdog" /d "%ROOT%" cmd /c ""%ROOT%\.venv\Scripts\python.exe" -u scripts\camera_watchdog.py"
start "bridge" /d "%ROOT%" cmd /c ""%ROOT%\.venv\Scripts\python.exe" -u scripts\xiaozhi_arm_bridge.py"

echo done. open http://127.0.0.1:8765/#dual
pause