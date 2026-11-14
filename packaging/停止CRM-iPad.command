#!/bin/bash
# 停止 iPad 版 CRM 服务
set -u
cd "$(dirname "$0")" || exit 1

PID_FILE="$PWD/.server.pid"
if [ -f "$PID_FILE" ]; then
    PID="$(cat "$PID_FILE" 2>/dev/null)"
    if [ -n "$PID" ] && kill -0 "$PID" 2>/dev/null; then
        kill "$PID" 2>/dev/null
        sleep 1
        kill -9 "$PID" 2>/dev/null || true
        echo "✅ CRM 服务已停止 (PID: $PID)"
    else
        echo "CRM 服务未在运行"
    fi
    rm -f "$PID_FILE"
else
    echo "CRM 服务未在运行"
fi
