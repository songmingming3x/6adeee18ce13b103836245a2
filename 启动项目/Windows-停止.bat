@echo off
chcp 65001 >nul
rem ==========================================
rem CRM 系统停止（Windows）
rem ==========================================

set "PID_DIR=%APPDATA%\CRM"
set "PID_FILE=%PID_DIR%\crm.pid"

if exist "%PID_FILE%" (
    set /p PID=<"%PID_FILE%"
    rem 检查进程是否存在
    tasklist /FI "PID eq %PID%" 2>nul | find /I "%PID%" >nul
    if %errorlevel%==0 (
        taskkill /PID %PID% /F >nul 2>nul
        echo CRM 系统已停止 ^(PID: %PID%^)
    ) else (
        echo CRM 系统未在运行
    )
    del /f /q "%PID_FILE%" >nul 2>nul
) else (
    rem 兜底：直接找占用 5001 端口的进程
    for /f "tokens=5" %%p in ('netstat -ano ^| findstr ":5001" ^| findstr "LISTENING"') do (
        echo 发现占用 5001 端口的进程 PID: %%p
        taskkill /PID %%p /F >nul 2>nul
        echo CRM 系统已停止
        goto :done
    )
    echo CRM 系统未在运行
)

:done
pause
exit /b 0
