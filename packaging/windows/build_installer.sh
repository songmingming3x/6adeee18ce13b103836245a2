#!/usr/bin/env bash
# 在 macOS/Linux 上交叉构建 Windows 安装包（无需 Windows 机器）
#
# 依赖：
#   - NSIS 编译器 makensis（macOS 可用 Homebrew 的 makensis，或自行下载 bottle 解压后指定 NSISDIR）
#   - python3 / pip（用于下载 Windows 版依赖 wheel）
#
# 用法：
#   NSISDIR=/path/to/nsis/share/nsis bash packaging/windows/build_installer.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

NSISDIR="${NSISDIR:?请设置 NSISDIR，指向 NSIS 的 share/nsis 目录}"
MAKENSIS="${MAKENSIS:-makensis}"

WORK="${WORK:-/tmp/crm_win_build}"
PY_VER="3.11.9"
PORTABLE_PY_URL="https://mirrors.aliyun.com/python-release/windows/python-${PY_VER}-embed-amd64.zip"
PIP_MIRROR="https://mirrors.aliyun.com/pypi/simple/"

rm -rf "$WORK"
mkdir -p "$WORK/wheels" "$WORK/payload"

echo "==> 下载 Windows 版嵌入式 Python ${PY_VER}"
curl -fsSL "$PORTABLE_PY_URL" -o "$WORK/python-embed.zip"
unzip -q "$WORK/python-embed.zip" -d "$WORK/payload/python"

echo "==> 下载 Windows wheel（版本与 macOS 包保持一致）"
python3 -m pip download -q -d "$WORK/wheels" --only-binary=:all: \
  --platform win_amd64 --python-version 311 --implementation cp \
  -i "$PIP_MIRROR" --trusted-host mirrors.aliyun.com \
  Flask==3.1.3 Flask-SQLAlchemy==3.1.1 SQLAlchemy==2.0.57 \
  python-docx==1.2.0 pypinyin==0.55.0 openpyxl==3.1.5

echo "==> 安装到 site-packages"
python3 -m pip install -q --no-compile --no-deps --target "$WORK/site" \
  --platform win_amd64 --python-version 311 --implementation cp "$WORK"/wheels/*.whl
rm -rf "$WORK/site/bin"
mkdir -p "$WORK/payload/python/Lib"
mv "$WORK/site" "$WORK/payload/python/Lib/site-packages"

echo "==> 配置 _pth"
printf 'python311.zip\n.\nLib\\site-packages\n\n#import site\n' > "$WORK/payload/python/python311._pth"

echo "==> 复制程序文件"
mkdir -p "$WORK/payload/app"
cp app.py config.py models.py migrate.py "$WORK/payload/app/"
cp -R blueprints templates static "$WORK/payload/app/"
cp packaging/launcher.py "$WORK/payload/app/"
cp packaging/使用说明-Windows.txt "$WORK/payload/使用说明.txt"

cat > "$WORK/payload/start-console.bat" <<'BAT'
@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在启动 CRM（命令行模式，出问题时把窗口内容截图发我）...
python\python.exe app\launcher.py
pause
BAT

echo "==> 编译安装包"
mkdir -p dist
(cd packaging/windows && NSISDIR="$NSISDIR" "$MAKENSIS" \
  -DPAYLOAD="$WORK/payload" -DOUTFILE="$ROOT/dist/CRM-Setup-Windows-x64.exe" installer.nsi)

echo "==> 生成免安装 zip（备用）"
rm -rf "$WORK/rel" && mkdir -p "$WORK/rel/CRM-Windows"
cp -R "$WORK"/payload/* "$WORK/rel/CRM-Windows/"
(cd "$WORK/rel" && zip -qr "$ROOT/dist/CRM-Windows-portable.zip" CRM-Windows)

echo "==> 完成"
ls -lh dist/CRM-Setup-Windows-x64.exe dist/CRM-Windows-portable.zip
