#!/bin/bash
# ==========================================
# 安装 CRM 到应用程序目录
# ==========================================

SCRIPT_DIR="$( cd "$( dirname "$0" )" && pwd )"
APP_NAME="CRM.app"
APP_PATH="$SCRIPT_DIR/$APP_NAME"
DEST_PATH="/Applications/$APP_NAME"

echo "======================================"
echo "  CRM 客户关系管理系统 - 安装到 Mac"
echo "======================================"
echo ""

# 检查源文件
if [ ! -d "$APP_PATH" ]; then
    echo "❌ 找不到 $APP_NAME"
    echo "请确保此脚本与 CRM.app 在同一目录下"
    exit 1
fi

# 检查 Python3
echo "🔍 检查环境..."
if ! command -v python3 &> /dev/null; then
    echo "❌ 未找到 Python 3"
    echo ""
    echo "请先安装 Python 3："
    echo "  • 官网下载: https://www.python.org/downloads/"
    echo "  • 或使用 Homebrew: brew install python"
    exit 1
fi
echo "✅ Python 3: $(python3 --version)"

# 安装依赖
echo ""
echo "📦 安装 Python 依赖..."
python3 -m pip install flask flask-sqlalchemy --quiet
if [ $? -eq 0 ]; then
    echo "✅ 依赖安装完成"
else
    echo "⚠️  依赖安装可能有问题，但会继续..."
fi

# 复制到应用程序目录
echo ""
echo "📲 安装到应用程序..."

if [ -d "$DEST_PATH" ]; then
    echo "   已存在旧版本，正在替换..."
    rm -rf "$DEST_PATH"
fi

cp -R "$APP_PATH" "$DEST_PATH"

# 因为 app.py 在项目目录，需要创建符号链接或者复制整个项目
# 更好的方式：把整个项目复制到 App 的 Resources 里
echo "   配置应用资源..."
rm -rf "$DEST_PATH/Contents/Resources"
mkdir -p "$DEST_PATH/Contents/Resources"

# 复制项目文件到 Resources
cp -R "$SCRIPT_DIR/app.py" "$DEST_PATH/Contents/Resources/"
cp -R "$SCRIPT_DIR/models.py" "$DEST_PATH/Contents/Resources/"
cp -R "$SCRIPT_DIR/config.py" "$DEST_PATH/Contents/Resources/"
cp -R "$SCRIPT_DIR/requirements.txt" "$DEST_PATH/Contents/Resources/"
cp -R "$SCRIPT_DIR/templates" "$DEST_PATH/Contents/Resources/"
cp -R "$SCRIPT_DIR/static" "$DEST_PATH/Contents/Resources/"

# 复制数据库（如果存在）
if [ -f "$SCRIPT_DIR/instance/crm.db" ]; then
    mkdir -p "$DEST_PATH/Contents/Resources/instance"
    cp "$SCRIPT_DIR/instance/crm.db" "$DEST_PATH/Contents/Resources/instance/"
fi

# 设置权限
chmod +x "$DEST_PATH/Contents/MacOS/CRM"

echo ""
echo "🎉 安装完成！"
echo ""
echo "📱 应用位置: /Applications/CRM.app"
echo "🚀 启动方式: 双击 CRM.app，或在 Launchpad 中打开"
echo "📝 数据位置: ~/Library/Application Support/CRM/"
echo "📋 日志位置: ~/Library/Logs/CRM.log"
echo ""
echo "提示：首次启动可能需要在"系统设置" → "隐私与安全性"中允许运行"
echo ""

# 询问是否立即打开
read -p "是否立即启动 CRM 系统？(y/n) " -n 1 -r
echo
if [[ $REPLY =~ ^[Yy]$ ]]; then
    open "$DEST_PATH"
fi

exit 0
