import os
import shutil
import sys
import secrets

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
APP_NAME = 'CRM'

# 旧版本把数据库/密钥/附件放在 App 包里的 instance/ 目录。
# 那个目录会随「安装到应用程序」整包替换而消失，属于数据丢失隐患，仅用于一次性迁移。
LEGACY_DATA_DIR = os.path.join(BASE_DIR, 'instance')


def _default_data_dir():
    """应用数据目录：数据库、密钥、合同附件都放这里，刻意放在 App 包外面。

    - macOS:   ~/Library/Application Support/CRM
    - Windows: %APPDATA%\\CRM
    - 其他:    $XDG_DATA_HOME/CRM 或 ~/.local/share/CRM

    这样升级/重装只替换代码包，用户数据不受影响。
    可用环境变量 CRM_DATA_DIR 覆盖（测试、便携部署用）。
    """
    override = (os.environ.get('CRM_DATA_DIR') or '').strip()
    if override:
        return os.path.abspath(os.path.expanduser(override))
    if sys.platform == 'darwin':
        base = os.path.expanduser('~/Library/Application Support')
    elif os.name == 'nt':
        base = (os.environ.get('APPDATA')
                or os.path.join(os.path.expanduser('~'), 'AppData', 'Roaming'))
    else:
        base = os.environ.get('XDG_DATA_HOME') or os.path.expanduser('~/.local/share')
    return os.path.join(base, APP_NAME)


DATA_DIR = _default_data_dir()


def _migrate_legacy_data():
    """把旧版留在 App 包 instance/ 里的数据复制到新数据目录。

    原则：
    - 只在新位置「还没有」该文件时复制，绝不覆盖已有数据；
    - 复制而不是移动，旧文件留在原处，出问题还能回退；
    - 迁移完成后不再使用旧目录。
    """
    moved = []
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
    except OSError:
        return moved

    for name in ('crm.db', 'crm.db-wal', 'crm.db-shm', 'secret_key'):
        src = os.path.join(LEGACY_DATA_DIR, name)
        dst = os.path.join(DATA_DIR, name)
        if os.path.exists(src) and not os.path.exists(dst):
            try:
                shutil.copy2(src, dst)
                moved.append(name)
            except OSError:
                pass

    legacy_uploads = os.path.join(LEGACY_DATA_DIR, 'uploads')
    new_uploads = os.path.join(DATA_DIR, 'uploads')
    if os.path.isdir(legacy_uploads) and not os.path.isdir(new_uploads):
        try:
            shutil.copytree(legacy_uploads, new_uploads)
            moved.append('uploads/')
        except OSError:
            pass
    return moved


# 显式传入 DATABASE_URL（测试/外部托管库）时，不碰用户数据目录，也不做迁移
_ENV_DATABASE_URL = (os.environ.get('DATABASE_URL') or '').strip()
if not _ENV_DATABASE_URL:
    _MIGRATED = _migrate_legacy_data()
    if _MIGRATED:
        print(f'[数据] 已从旧目录 instance/ 迁移到 {DATA_DIR}: {", ".join(_MIGRATED)}')


def _load_secret_key():
    """优先读环境变量，其次读数据目录下的 secret_key，最后自动生成并落盘。

    避免把密钥硬编码进源码（原实现是一个固定字符串，拿到代码即可伪造 session）。
    """
    env_key = (os.environ.get('SECRET_KEY') or '').strip()
    if env_key:
        return env_key

    key_file = os.path.join(DATA_DIR, 'secret_key')
    try:
        if os.path.exists(key_file):
            with open(key_file, 'r', encoding='utf-8') as f:
                key = f.read().strip()
            if key:
                return key
        os.makedirs(DATA_DIR, exist_ok=True)
        key = secrets.token_hex(32)
        with open(key_file, 'w', encoding='utf-8') as f:
            f.write(key)
        return key
    except OSError:
        # 目录不可写时退化为进程内临时密钥（重启后 session 失效，不影响功能）
        return secrets.token_hex(32)


class Config:
    DATA_DIR = DATA_DIR
    SECRET_KEY = _load_secret_key()
    SQLALCHEMY_DATABASE_URI = _ENV_DATABASE_URL or \
        'sqlite:///' + os.path.join(DATA_DIR, 'crm.db')
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    JSON_AS_ASCII = False
    # 本地开发默认开调试；部署时设置 FLASK_DEBUG=0
    DEBUG = os.environ.get('FLASK_DEBUG', '1') != '0'
