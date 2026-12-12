@echo off
chcp 65001 >nul
cd /d "%~dp0"
title AIoT simulator (MQTT)

rem ---- publish telemetry to the same broker the backend listens on ----
.venv\Scripts\python.exe simulator\device_sim.py --transport mqtt ^
  --host broker.emqx.io --port 1883 --tenant qicongwu ^
  --device dev-001 --key dev-secret-001 --interval 2

echo.
echo   simulator stopped. press any key to close.
pause >nul
