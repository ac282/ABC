@echo off
chcp 65001 >nul
setlocal
set ROOT=D:\机械臂操控系统
cd /d "%ROOT%"

echo [1/6] 清理旧进程...
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { $_.CommandLine -like '*uvicorn*' -or $_.CommandLine -like '*openmv_usb_mjpeg*' -or $_.CommandLine -like '*xiaozhi_arm_bridge*' -or $_.CommandLine -like '*camera_watchdog*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
timeout /t 3 /nobreak >nul

echo [2/6] 启动 1 号机服务 (8765)...
start "arm1" cmd /c "set AXIS_NO_AUTO_CONNECT=1&& "%ROOT%\.venv\Scripts\python.exe" -m uvicorn server.main:app --host 127.0.0.1 --port 8765"

echo [3/6] 启动 2 号机服务 (8766)...
start "arm2" cmd /c "set AXIS_NO_AUTO_CONNECT=1&& set AXIS_CAMERA_URL=http://127.0.0.1:8102/snapshot&& set AXIS_DATA_DIR=%ROOT%\data_arm2&& "%ROOT%\.venv\Scripts\python.exe" -m uvicorn server.main:app --host 127.0.0.1 --port 8766"

echo [4/6] 启动两路摄像头...
start "cam1" cmd /c ""%ROOT%\.venv\Scripts\python.exe" -u scripts\openmv_usb_mjpeg.py --port COM19 --http-port 8101"
start "cam2" cmd /c ""%ROOT%\.venv\Scripts\python.exe" -u scripts\openmv_usb_mjpeg.py --port COM20 --http-port 8102"

echo [5/6] 等待服务就绪...
timeout /t 15 /nobreak >nul

echo [6/6] 连接两台机械臂...
powershell -NoProfile -Command "foreach ($p in 8765,8766) { $port = if ($p -eq 8765) { 'COM14' } else { 'COM15' }; $b = '{\"port\":\"' + $port + '\",\"baudrate\":115200,\"protocol\":\"micropython\"}'; try { Invoke-RestMethod -Uri (\"http://127.0.0.1:\" + $p + \"/api/device/connect\") -Method Post -ContentType 'application/json' -Body $b -TimeoutSec 30 | Out-Null } catch {} }"

echo 启动摄像头看门狗...
start "watchdog" cmd /c ""%ROOT%\.venv\Scripts\python.exe" -u scripts\camera_watchdog.py"
echo 启动小智桥接...
start "bridge" cmd /c ""%ROOT%\.venv\Scripts\python.exe" -u scripts\xiaozhi_arm_bridge.py"

echo.
echo 完成！ 打开 http://127.0.0.1:8765/#dual
pause