#!/bin/bash
# ==========================================
# 停止 CRM 系统服务（macOS）
# ==========================================

PID_FILE="$HOME/Library/Application Support/CRM/crm.pid"

if [ -f "$PID_FILE" ]; then
    PID=$(cat "$PID_FILE")
    if kill -0 "$PID" 2>/dev/null; then
        kill "$PID"
        sleep 0.5
        # 强制结束
        if kill -0 "$PID" 2>/dev/null; then
            kill -9 "$PID"
        fi
        echo "CRM 系统已停止 (PID: $PID)"
    else
        echo "CRM 系统未在运行"
    fi
    rm -f "$PID_FILE"
else
    echo "CRM 系统未在运行"
fi

exit 0
