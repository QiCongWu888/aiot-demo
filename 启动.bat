@echo off
chcp 65001 >nul
cd /d "%~dp0"
set LLM_MODE=mock
set MQTT_ENABLED=false
set DB_PATH=%~dp0aiot_demo.db
set DEVICE_KEYS={"dev-001":"dev-secret-001"}
echo.
echo   AIoT 演示后端启动中 ...
echo   浏览器打开: http://127.0.0.1:8000/
echo   设备 ID: dev-001    设备密钥: dev-secret-001
echo   关掉这个窗口 = 停止服务
echo.
set "CHROME=%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"
if exist "%CHROME%" (
    start "" "%CHROME%" "http://127.0.0.1:8000/"
) else (
    echo Chrome 没找到，改用系统默认浏览器
    start "" "http://127.0.0.1:8000/"
)
.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
pause
