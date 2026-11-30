@echo off
chcp 65001 >nul
setlocal
rem Use the folder this script lives in -- avoids any non-ASCII path in cmd.
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
cd /d "%ROOT%"

echo [1/6] stopping old processes...
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { $_.CommandLine -like '*uvicorn*' -or $_.CommandLine -like '*openmv_usb_mjpeg*' -or $_.CommandLine -like '*xiaozhi_arm_bridge*' -or $_.CommandLine -like '*camera_watchdog*' -or $_.CommandLine -like '*camera_supervisor*' -or $_.CommandLine -like '*system_supervisor*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
timeout /t 3 /nobreak >nul

echo [2/6] starting arm1 service on 8765...
start "arm1" /d "%ROOT%" cmd /c "set AXIS_NO_AUTO_CONNECT=1&& "%ROOT%\.venv\Scripts\python.exe" -m uvicorn server.main:app --host 127.0.0.1 --port 8765"

echo [3/6] starting arm2 service on 8766...
start "arm2" /d "%ROOT%" cmd /c "set AXIS_NO_AUTO_CONNECT=1&& set AXIS_CAMERA_URL=http://127.0.0.1:8102/snapshot&& set AXIS_DATA_DIR=%ROOT%\data_arm2&& "%ROOT%\.venv\Scripts\python.exe" -m uvicorn server.main:app --host 127.0.0.1 --port 8766"

rem Camera serials differ per machine: override with AXIS_CAM1_SERIAL / AXIS_CAM2_SERIAL.
set "CAM1=%AXIS_CAM1_SERIAL%"
if "%CAM1%"=="" set "CAM1=3180345E3532"
set "CAM2=%AXIS_CAM2_SERIAL%"
if "%CAM2%"=="" set "CAM2=315E34473532"

echo [4/6] starting system supervisor...
rem The supervisor owns the arm services, both camera bridges and the voice
rem bridge: it restarts whatever dies and keeps running across USB replugs.
start "supervisor" /d "%ROOT%" cmd /c ""%ROOT%\.venv\Scripts\python.exe" -u scripts\system_supervisor.py"

echo [5/6] waiting for services...
timeout /t 15 /nobreak >nul

echo connecting both arms...
rem Arm boards are picked by USB PID (CH340K), the XiaoZhi voice module (CH340) is skipped.
"%ROOT%\.venv\Scripts\python.exe" "%ROOT%\scripts\connect_arms.py"

echo [6/6] starting voice bridge...
start "bridge" /d "%ROOT%" cmd /c ""%ROOT%\.venv\Scripts\python.exe" -u scripts\xiaozhi_arm_bridge.py"

echo done. open http://127.0.0.1:8765/#dual
pause