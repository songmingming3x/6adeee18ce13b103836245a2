#!/bin/bash
# ==========================================
# 卸载 CRM 应用
# ==========================================

echo "======================================"
echo "  卸载 CRM 客户关系管理系统"
echo "======================================"
echo ""

APP_PATH="/Applications/CRM.app"
SUPPORT_DIR="$HOME/Library/Application Support/CRM"
LOG_FILE="$HOME/Library/Logs/CRM.log"

# 停止服务
echo "🛑 停止运行中的服务..."
PID_FILE="$SUPPORT_DIR/crm.pid"
if [ -f "$PID_FILE" ]; then
    PID=$(cat "$PID_FILE")
    if kill -0 "$PID" 2>/dev/null; then
        kill "$PID" 2>/dev/null
        sleep 0.5
        kill -9 "$PID" 2>/dev/null
    fi
fi

# 删除应用
if [ -d "$APP_PATH" ]; then
    echo "🗑️  删除应用..."
    rm -rf "$APP_PATH"
    echo "   已删除: $APP_PATH"
else
    echo "ℹ️  应用程序目录中未找到 CRM.app"
fi

# 询问是否删除数据
echo ""
read -p "是否同时删除客户数据和日志？(y/n) " -n 1 -r
echo
if [[ $REPLY =~ ^[Yy]$ ]]; then
    if [ -d "$SUPPORT_DIR" ]; then
        rm -rf "$SUPPORT_DIR"
        echo "🗑️  已删除数据目录: $SUPPORT_DIR"
    fi
    if [ -f "$LOG_FILE" ]; then
        rm -f "$LOG_FILE"
        echo "🗑️  已删除日志文件: $LOG_FILE"
    fi
fi

echo ""
echo "✅ 卸载完成"
exit 0
