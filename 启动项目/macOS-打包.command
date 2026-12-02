#!/usr/bin/env bash
# ==========================================
# 一键打包 macOS 免安装版
# 产物：dist/CRM-macOS.zip（内含 CRM.app + 使用说明，双击即可运行，无需装 Python）
# ==========================================
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

VENV="${VENV:-/tmp/crm_build}"

if [ ! -d "$VENV" ]; then
  echo "==> 创建构建环境 $VENV"
  python3 -m venv "$VENV"
fi

echo "==> 安装依赖"
"$VENV/bin/pip" -q install --upgrade pip
"$VENV/bin/pip" -q install -r requirements.txt pyinstaller

echo "==> 清理旧产物"
rm -rf build dist

echo "==> PyInstaller 打包"
"$VENV/bin/pyinstaller" packaging/crm.spec --noconfirm --clean

echo "==> 组装发布目录"
REL="dist/CRM-macOS"
mkdir -p "$REL"
cp -R dist/CRM.app "$REL/"
cp packaging/使用说明.txt "$REL/"
cp packaging/首次打开.command "$REL/"
chmod +x "$REL/首次打开.command"

echo "==> 压缩"
ditto -c -k --sequesterRsrc --keepParent "$REL" "dist/CRM-macOS.zip"

echo "==> 完成"
du -sh dist/CRM.app "dist/CRM-macOS.zip"

if [ -t 0 ]; then
  echo
  read -n 1 -r -p "按任意键关闭窗口..."
fi
