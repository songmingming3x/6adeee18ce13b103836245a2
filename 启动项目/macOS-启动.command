#!/bin/bash
# ==========================================
# CRM 系统启动（macOS）
# 双击打开项目根目录的 CRM.app：自动装依赖、起服务、开浏览器
# ==========================================

DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$DIR/.." && pwd)"

if [ -d "$ROOT/CRM.app" ]; then
    open "$ROOT/CRM.app"
else
    echo "❌ 找不到 CRM.app（应位于项目根目录）"
    echo "如需免 Python 运行，请双击 macOS-打包.command 生成独立 App。"
    read -n 1 -r -p "按任意键关闭窗口..."
fi
