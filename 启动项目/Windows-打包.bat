@echo off
chcp 65001 >nul
setlocal
rem 脚本在「启动项目」里，切到项目根目录
cd /d "%~dp0.."

echo ==^> 检查 Python
where py >nul 2>nul
if errorlevel 1 (
  echo 未找到 Python。请先安装 Python 3.9 及以上版本：https://www.python.org/downloads/windows/
  echo 安装时务必勾选 "Add python.exe to PATH"。
  pause
  exit /b 1
)

if not exist ".venv-build" (
  echo ==^> 创建构建环境
  py -3 -m venv .venv-build || goto :fail
)

echo ==^> 安装依赖
.venv-build\Scripts\python.exe -m pip install --upgrade pip >nul
.venv-build\Scripts\python.exe -m pip install -r requirements.txt pyinstaller || goto :fail

echo ==^> 清理旧产物
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist

echo ==^> 打包
.venv-build\Scripts\pyinstaller.exe packaging\crm-windows.spec --noconfirm --clean || goto :fail

echo ==^> 组装
if not exist "dist\CRM-Windows" mkdir "dist\CRM-Windows"
xcopy /e /i /y "dist\CRM" "dist\CRM-Windows\CRM" >nul
copy /y "packaging\使用说明-Windows.txt" "dist\CRM-Windows\" >nul

echo ==^> 压缩
powershell -NoProfile -Command "Compress-Archive -Path 'dist\CRM-Windows\*' -DestinationPath 'dist\CRM-Windows.zip' -Force"

echo.
echo 完成：dist\CRM-Windows.zip
echo 解压后双击其中的 CRM\CRM.exe 即可运行（无需安装 Python）。
dir "dist\CRM-Windows.zip"
pause
exit /b 0

:fail
echo.
echo 打包失败，请把上面的报错发给我。
pause
exit /b 1
