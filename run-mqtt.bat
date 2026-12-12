@echo off
chcp 65001 >nul
cd /d "%~dp0"
title AIoT backend (MQTT on)

rem ---- mock LLM, real MQTT through a public broker ----
set LLM_MODE=mock
set MQTT_ENABLED=true
set MQTT_HOST=broker.emqx.io
set MQTT_PORT=1883
set MQTT_TENANT=qicongwu
set DB_PATH=%~dp0aiot_demo.db
set DEVICE_KEYS={"dev-001":"dev-secret-001"}

echo.
echo   AIoT backend starting...
echo   Dashboard : http://127.0.0.1:8000/
echo   Device    : dev-001 / dev-secret-001
echo   MQTT      : broker.emqx.io:1883  tenant=qicongwu
echo.
echo   Now double-click "run-simulator.bat" in the second window.
echo   Close this window to stop the server.
echo.
start "" http://127.0.0.1:8000/
.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
pause
