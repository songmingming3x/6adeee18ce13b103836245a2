@echo off
chcp 65001 >nul
rem ==========================================
rem CRM 系统启动（Windows）
rem 依赖本机 Python：首次运行会自动建 venv 并安装依赖
rem ==========================================

set "SCRIPT_DIR=%~dp0"
rem 脚本在「启动项目」子目录里，项目根目录是上一级
cd /d "%SCRIPT_DIR%.."

set "PID_DIR=%APPDATA%\CRM"
set "PID_FILE=%PID_DIR%\crm.pid"
set "LOG_FILE=%APPDATA%\CRM\crm.log"

echo ======================================
echo   CRM 客户关系管理系统 - 启动中
echo ======================================
echo.

rem 检查 Python
where python >nul 2>nul
if %errorlevel% neq 0 (
    echo ❌ 未找到 Python
    echo 请先安装: https://www.python.org/downloads/
    pause
    exit /b 1
)

for /f "tokens=*" %%v in ('python --version 2^>^&1') do echo ✅ Python: %%v

rem 启用延迟变量扩展
setlocal enabledelayedexpansion

rem 检查是否已在运行
if exist "%PID_FILE%" (
    set /p OLD_PID=<"%PID_FILE%"
    tasklist /FI "PID eq !OLD_PID!" 2>nul | find /I "!OLD_PID!" >nul
    if !errorlevel!==0 (
        echo ⚠️  CRM 已在运行 ^(PID: !OLD_PID!^)
        echo    如需重启，请先运行 Windows-停止.bat
        pause
        exit /b 0
    )
    del /f /q "%PID_FILE%" >nul 2>nul
)

rem 安装依赖（首次运行）
if not exist "venv" (
    echo 📦 首次运行，安装虚拟环境和依赖...
    python -m venv venv
    call venv\Scripts\activate.bat
    pip install -r requirements.txt --quiet
    echo ✅ 依赖安装完成
) else (
    call venv\Scripts\activate.bat
)

rem 创建 PID 目录
if not exist "%PID_DIR%" mkdir "%PID_DIR%"

rem 后台启动
echo 🚀 启动服务...
start "CRM-Server" /B python app.py > "%LOG_FILE%" 2>&1

rem 等待启动，然后从端口反查 PID
timeout /t 2 /nobreak >nul

for /f "tokens=5" %%p in ('netstat -ano ^| findstr ":5001" ^| findstr "LISTENING"') do (
    echo %%p > "%PID_FILE%"
    goto :found_pid
)

:found_pid
echo.
echo ======================================
echo   ✅ CRM 系统已启动！
echo ======================================
echo   📍 地址: http://localhost:5001
echo   📝 日志: %LOG_FILE%
echo ======================================
echo.

rem 打开浏览器
start "" "http://localhost:5001"

endlocal
exit /b 0
