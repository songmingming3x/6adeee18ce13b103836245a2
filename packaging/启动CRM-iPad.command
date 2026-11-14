#!/bin/bash
# ==========================================
# CRM · iPad 版启动脚本
#
# 作用：在 Mac 上启动 CRM 服务并监听局域网，
#       iPad 通过 Safari 访问同一 Wi-Fi 下的 Mac 地址即可使用。
#
# 数据不会写进本文件夹，数据库固定在：
#   ~/Library/Application Support/CRM/crm.db
# ==========================================

set -u
cd "$(dirname "$0")" || exit 1
ROOT="$PWD"

DATA_DIR="$HOME/Library/Application Support/CRM"
DB_FILE="$DATA_DIR/crm.db"
PID_FILE="$ROOT/.server.pid"
LOG_FILE="$ROOT/.server.log"
PORT="${PORT:-5001}"

echo "======================================"
echo "  CRM 客户关系管理系统 · iPad 版"
echo "======================================"
echo ""

# 已在运行则直接打开浏览器
if [ -f "$PID_FILE" ]; then
    OLD_PID="$(cat "$PID_FILE" 2>/dev/null)"
    if [ -n "$OLD_PID" ] && kill -0 "$OLD_PID" 2>/dev/null; then
        echo "✅ 服务已在运行 (PID: $OLD_PID)"
        echo "   数据库: $DB_FILE"
        open "http://127.0.0.1:$PORT" 2>/dev/null
        exit 0
    fi
    rm -f "$PID_FILE"
fi

# 检查 Python
if ! command -v python3 >/dev/null 2>&1; then
    echo "❌ 未找到 python3，请先安装 Python 3：https://www.python.org/downloads/"
    read -r -p "按回车关闭..." _
    exit 1
fi

# 首次运行创建独立虚拟环境，不污染系统 Python
if [ ! -x ".venv/bin/python" ]; then
    echo "📦 首次运行：正在创建运行环境（需要联网，约 1-2 分钟）..."
    python3 -m venv .venv || { echo "❌ 创建虚拟环境失败"; read -r -p "按回车关闭..." _; exit 1; }
    .venv/bin/pip install -q --upgrade pip
    if ! .venv/bin/pip install -q -r requirements.txt; then
        echo "❌ 依赖安装失败，请检查网络后重试"
        read -r -p "按回车关闭..." _
        exit 1
    fi
    echo "✅ 运行环境准备完成"
fi

# 找一个可用端口（5001 被占用时自动顺延）
while lsof -ti "tcp:$PORT" >/dev/null 2>&1; do
    PORT=$((PORT + 1))
done

mkdir -p "$DATA_DIR"
export HOST=0.0.0.0
export PORT
export FLASK_DEBUG=0

echo "🚀 正在启动服务（端口 ${PORT}）..."
nohup .venv/bin/python app.py >>"$LOG_FILE" 2>&1 &
SERVER_PID=$!
echo "$SERVER_PID" >"$PID_FILE"

# 等待端口就绪
for _ in 1 2 3 4 5 6 7 8 9 10; do
    if curl -s -o /dev/null "http://127.0.0.1:$PORT/"; then
        break
    fi
    sleep 0.6
done

if ! kill -0 "$SERVER_PID" 2>/dev/null; then
    echo "❌ 服务启动失败，日志：$LOG_FILE"
    tail -20 "$LOG_FILE" 2>/dev/null
    rm -f "$PID_FILE"
    read -r -p "按回车关闭..." _
    exit 1
fi

if [ -f "$DB_FILE" ]; then
    echo "🗄  数据库：$DB_FILE"
else
    echo "🗄  数据库：$DB_FILE"
    echo "   （首次启动会自动创建，现有数据不会受影响）"
fi
echo "📝 日志：$LOG_FILE"
echo ""
echo "iPad 访问地址（iPad 与 Mac 需在同一个 Wi-Fi）："
IPS="$(ifconfig 2>/dev/null | grep 'inet ' | grep -v '127.0.0.1' | awk '{print $2}')"
if [ -n "$IPS" ]; then
    for ip in $IPS; do
        echo "   http://$ip:$PORT"
    done
else
    echo "   未检测到局域网 IP，请到「系统设置 → 网络」查看 Mac 的 IP 地址"
fi
echo ""
echo "本机访问：http://127.0.0.1:$PORT"
echo "关闭服务：双击「停止CRM-iPad.command」"
echo "======================================"

open "http://127.0.0.1:$PORT" 2>/dev/null || true

# 保持窗口显示几秒，方便看到 iPad 地址
sleep 2
