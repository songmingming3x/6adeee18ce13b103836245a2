#!/usr/bin/env bash
# ==========================================
# 一键打包「iPad 版」CRM
#
# 说明：iPad 无法直接运行 Python + SQLite，所以这里打包的是
#      「Mac 端服务 + iPad 浏览器全屏 App（PWA）」的发布包。
#
# 用法（在项目根目录执行）：
#   bash packaging/build_ipad.sh
#
# 产物：
#   dist/CRM-iPad/                 可直接运行的目录
#   dist/CRM-iPad-YYYYMMDD.zip     发给使用者的压缩包
# ==========================================
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

STAMP="$(date +%Y%m%d)"
REL="dist/CRM-iPad"
ZIP="dist/CRM-iPad-${STAMP}.zip"

echo "==> 清理旧目录"
rm -rf "$REL"

echo "==> 复制程序文件"
mkdir -p "$REL"
rsync -a \
    --exclude '/.git' \
    --exclude '/.trae' \
    --exclude '/.trae-html-share-packages' \
    --exclude '/build' \
    --exclude '/dist' \
    --exclude '/CRM.app' \
    --exclude '/instance' \
    --exclude '/tests' \
    --exclude '/packaging' \
    --exclude '/gacha-game' \
    --exclude '/venv' \
    --exclude '/.venv' \
    --exclude '/.screenshots' \
    --exclude '/.pytest_cache' \
    --exclude '/.mypy_cache' \
    --exclude '/.ruff_cache' \
    --exclude '/.vscode' \
    --exclude '/.idea' \
    --exclude '__pycache__' \
    --exclude '*.pyc' \
    --exclude '*.log' \
    --exclude '.server.log' \
    --exclude '.server.pid' \
    --exclude '.DS_Store' \
    --exclude '/*.command' \
    --exclude '/*.bat' \
    --exclude '/README.md' \
    --exclude '/crm_mcp_server.py' \
    ./ "$REL"/

echo "==> 加入启动脚本与使用说明"
cp "packaging/启动CRM-iPad.command" "$REL/"
cp "packaging/停止CRM-iPad.command" "$REL/"
cp "packaging/使用说明-iPad.md" "$REL/使用说明.md"
chmod +x "$REL/启动CRM-iPad.command" "$REL/停止CRM-iPad.command"

echo "==> 压缩"
rm -f "$ZIP"
ditto -c -k --norsrc --noextattr --keepParent "$REL" "$ZIP"

echo ""
echo "==> 打包完成"
echo "    目录：$ROOT/$REL"
echo "    压缩包：$ROOT/$ZIP"
echo "    数据库不随包分发，位置：$HOME/Library/Application Support/CRM/crm.db"
echo ""
echo "在 iPad 上使用："
echo "  1. 在 Mac 上解压 zip，双击「启动CRM-iPad.command」"
echo "  2. iPad 与 Mac 同一 Wi-Fi，Safari 打开终端里显示的 http://192.168.x.x:5001"
echo "  3. Safari 分享按钮 →「添加到主屏幕」"
