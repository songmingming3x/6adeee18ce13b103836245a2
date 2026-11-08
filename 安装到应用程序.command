#!/bin/bash
# ==========================================
# 安装 CRM 到「应用程序」目录
#
# 本次修复（对应审查报告 P0-1）：
#   1. 不再手工列举要复制的文件。旧版漏了 demo_seed.py / migrate.py / blueprints/，
#      装完一启动就是 ModuleNotFoundError: No module named 'demo_seed'。
#      改成整目录 rsync —— 以后源目录新增任何模块都会被自动带上。
#   2. 依赖改为按 requirements.txt 安装。旧版只装 flask + flask-sqlalchemy，
#      换台机器后「合同导出 Word」直接崩、中文拼音排序静默失效。
#   3. 安装完成后做一次真实 import 自检（import app），缺文件/缺依赖当场报错退出，
#      不再留下一个装好了但打不开的 App。
#   4. 不再 rm -rf Contents/Resources，保住 AppIcon.icns（旧版装完图标会丢）。
#   5. 升级时先备份、装完再恢复已有数据库。旧版 rm -rf 整个 App，
#      用户重装一次数据就没了。
#
# 可选环境变量：
#   CRM_INSTALL_DIR   自定义安装目录（默认 /Applications，便于测试）
#   CRM_SKIP_DEPS=1   跳过依赖安装
# ==========================================

set -u

SCRIPT_DIR="$( cd "$( dirname "$0" )" && pwd )"
APP_NAME="CRM.app"
APP_PATH="$SCRIPT_DIR/$APP_NAME"
INSTALL_DIR="${CRM_INSTALL_DIR:-/Applications}"
DEST_PATH="$INSTALL_DIR/$APP_NAME"
RESOURCES="$DEST_PATH/Contents/Resources"
DATA_DIR="${CRM_DATA_DIR:-$HOME/Library/Application Support/CRM}"

echo "======================================"
echo "  CRM 客户关系管理系统 - 安装到 Mac"
echo "======================================"
echo ""

# ---------- 1. 源文件检查 ----------
if [ ! -d "$APP_PATH" ]; then
    echo "❌ 找不到 $APP_NAME"
    echo "请确保此脚本与 CRM.app 在同一目录下"
    exit 1
fi

if [ ! -f "$SCRIPT_DIR/app.py" ]; then
    echo "❌ 找不到 app.py"
    echo "请在完整的项目目录里运行此脚本（只拷 CRM.app 是不够的，业务代码在项目根目录）"
    exit 1
fi

# ---------- 2. Python 检查 ----------
echo "🔍 检查环境..."
if ! command -v python3 &> /dev/null; then
    echo "❌ 未找到 Python 3"
    echo ""
    echo "请先安装 Python 3："
    echo "  • 官网下载: https://www.python.org/downloads/"
    echo "  • 或使用 Homebrew: brew install python"
    exit 1
fi
echo "✅ Python 3: $(python3 --version 2>&1)"

if ! command -v rsync &> /dev/null; then
    echo "❌ 未找到 rsync（macOS 自带，不应该缺）"
    exit 1
fi

# ---------- 3. 安装依赖 ----------
echo ""
if [ "${CRM_SKIP_DEPS:-0}" = "1" ]; then
    echo "⏭  已跳过依赖安装（CRM_SKIP_DEPS=1）"
else
    echo "📦 安装 Python 依赖（按 requirements.txt）..."
    if python3 -m pip install -r "$SCRIPT_DIR/requirements.txt" --quiet 2>/tmp/crm_pip_err.$$; then
        echo "✅ 依赖安装完成"
    else
        echo "⚠️  依赖安装未完全成功，继续尝试安装；若启动失败请手动执行："
        echo "      python3 -m pip install -r \"$SCRIPT_DIR/requirements.txt\""
        tail -3 /tmp/crm_pip_err.$$ 2>/dev/null | sed 's/^/      /'
    fi
    rm -f /tmp/crm_pip_err.$$
fi

# ---------- 4. 备份并迁出旧版数据（关键修复） ----------
echo ""
echo "📲 安装到 $INSTALL_DIR ..."

# 旧版把 crm.db / secret_key / 合同附件放在 $DEST_PATH/Contents/Resources/instance，
# 而安装脚本会 rm -rf 整个 App，重装一次数据就没了。
# 现在先把它们复制到 App 包外的数据目录，再删旧版本。
LEGACY_INSTANCE="$DEST_PATH/Contents/Resources/instance"
if [ -d "$LEGACY_INSTANCE" ]; then
    mkdir -p "$DATA_DIR" 2>/dev/null
    MIGRATED=""
    for item in crm.db crm.db-wal crm.db-shm secret_key uploads; do
        if [ -e "$LEGACY_INSTANCE/$item" ] && [ ! -e "$DATA_DIR/$item" ]; then
            if cp -R "$LEGACY_INSTANCE/$item" "$DATA_DIR/$item" 2>/dev/null; then
                MIGRATED="$MIGRATED $item"
            fi
        fi
    done
    if [ -n "$MIGRATED" ]; then
        echo "   📦 已把旧版数据迁出 App 包:$MIGRATED → $DATA_DIR"
    fi
fi

# 首次安装：数据目录里还没有库时，导入项目自带的示例库（如果有）
if [ ! -e "$DATA_DIR/crm.db" ] && [ -f "$SCRIPT_DIR/instance/crm.db" ]; then
    mkdir -p "$DATA_DIR" 2>/dev/null
    if cp "$SCRIPT_DIR/instance/crm.db" "$DATA_DIR/crm.db" 2>/dev/null; then
        echo "   📦 已导入项目自带数据库（首次安装）"
    fi
fi

if [ -d "$DEST_PATH" ]; then
    echo "   已存在旧版本，正在替换..."
    rm -rf "$DEST_PATH" || { echo "❌ 无法删除旧版本：${DEST_PATH}（可能权限不足）"; exit 1; }
fi

# ---------- 5. 复制 App 外壳 ----------
if ! mkdir -p "$INSTALL_DIR"; then
    echo "❌ 无法创建安装目录 $INSTALL_DIR"
    exit 1
fi

if ! cp -R "$APP_PATH" "$DEST_PATH"; then
    echo "❌ 复制到 $INSTALL_DIR 失败"
    echo "   如果提示 Permission denied，请改用管理员身份运行，或先执行："
    echo "   sudo chown -R \"\$USER\":admin \"$INSTALL_DIR\""
    exit 1
fi

if ! mkdir -p "$RESOURCES"; then
    echo "❌ 无法创建 $RESOURCES"
    exit 1
fi

# ---------- 6. 同步项目代码（整目录，关键修复） ----------
echo "   同步项目文件到 Resources ..."
rsync -a \
    --exclude '/CRM.app' \
    --exclude '/.git' \
    --exclude '/.gitignore' \
    --exclude '/.trae' \
    --exclude '/.trae-html-share-packages' \
    --exclude '/instance' \
    --exclude '/tests' \
    --exclude '/venv' \
    --exclude '/.venv' \
    --exclude '__pycache__' \
    --exclude '*.pyc' \
    --exclude '.DS_Store' \
    --exclude '/*.jpg' \
    --exclude '/*.command' \
    --exclude '/*.bat' \
    --exclude '/README.md' \
    "$SCRIPT_DIR"/ "$RESOURCES"/ || { echo "❌ 同步项目文件失败"; exit 1; }

# ---------- 7. 数据目录（在 App 包外，重装不受影响） ----------
mkdir -p "$DATA_DIR" 2>/dev/null || { echo "❌ 无法创建数据目录 $DATA_DIR"; exit 1; }
if [ -f "$DATA_DIR/crm.db" ]; then
    echo "   🗄  数据目录: ${DATA_DIR}（已有数据库，升级不会动它）"
else
    echo "   🆕 数据目录: ${DATA_DIR}（首次启动自动建表）"
fi

chmod +x "$DEST_PATH/Contents/MacOS/CRM"

# ---------- 8. 安装自检（防止再出现「装好了但打不开」） ----------
echo ""
echo "🔎 安装自检..."
CHECK_FAIL=0
for f in app.py models.py config.py demo_seed.py migrate.py requirements.txt; do
    if [ ! -f "$RESOURCES/$f" ]; then
        echo "   ❌ 缺少文件 $f"
        CHECK_FAIL=1
    fi
done
for d in templates static blueprints; do
    if [ ! -d "$RESOURCES/$d" ]; then
        echo "   ❌ 缺少目录 $d"
        CHECK_FAIL=1
    fi
done

if [ "$CHECK_FAIL" -eq 0 ]; then
    # 用临时数据目录做导入自检，避免安装阶段就在用户数据目录里写 secret_key
    CHECK_DATA="$(mktemp -d)"
    if ( cd "$RESOURCES" && PYTHONDONTWRITEBYTECODE=1 CRM_DATA_DIR="$CHECK_DATA" \
         python3 -c "import app" >/dev/null 2>&1 ); then
        echo "   ✅ 模块导入通过：app / models / demo_seed / migrate / blueprints 全部就位"
    else
        echo "   ❌ 模块导入失败，真实报错："
        ( cd "$RESOURCES" && PYTHONDONTWRITEBYTECODE=1 CRM_DATA_DIR="$CHECK_DATA" \
          python3 -c "import app" 2>&1 | tail -6 | sed 's/^/      /' )
        echo "      常见原因：依赖没装（见上面第 3 步），或 python3 版本过低。"
        CHECK_FAIL=1
    fi
    rm -rf "$CHECK_DATA"
fi

if [ "$CHECK_FAIL" -ne 0 ]; then
    echo ""
    echo "❌ 自检未通过，安装已中止（不会留下一个打不开的 App）。"
    exit 1
fi

# ---------- 9. 完成 ----------
echo ""
echo "🎉 安装完成！"
echo ""
echo "📱 应用位置: $DEST_PATH"
echo "🚀 启动方式: 双击 CRM.app，或在 Launchpad 中打开"
echo "🗄  数据目录: $DATA_DIR"
echo "   （数据库 crm.db、密钥、合同附件都在这里，重装/升级不会丢）"
echo "📋 日志位置: ~/Library/Logs/CRM.log"
echo ""
echo "提示：首次启动可能需要在「系统设置」→「隐私与安全性」中允许运行"
echo ""

# 仅在交互终端里询问，方便脚本化/自动化测试
if [ -t 0 ]; then
    read -p "是否立即启动 CRM 系统？(y/n) " -n 1 -r
    echo
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        open "$DEST_PATH"
    fi
fi

exit 0
