import os
import secrets

BASE_DIR = os.path.abspath(os.path.dirname(__file__))


def _load_secret_key():
    """优先读环境变量，其次读 instance/secret_key，最后自动生成并落盘。

    避免把密钥硬编码进源码（原实现是一个固定字符串，拿到代码即可伪造 session）。
    """
    env_key = (os.environ.get('SECRET_KEY') or '').strip()
    if env_key:
        return env_key

    key_file = os.path.join(BASE_DIR, 'instance', 'secret_key')
    try:
        if os.path.exists(key_file):
            with open(key_file, 'r', encoding='utf-8') as f:
                key = f.read().strip()
            if key:
                return key
        os.makedirs(os.path.dirname(key_file), exist_ok=True)
        key = secrets.token_hex(32)
        with open(key_file, 'w', encoding='utf-8') as f:
            f.write(key)
        return key
    except OSError:
        # 目录不可写时退化为进程内临时密钥（重启后 session 失效，不影响功能）
        return secrets.token_hex(32)


class Config:
    SECRET_KEY = _load_secret_key()
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL') or \
        'sqlite:///' + os.path.join(BASE_DIR, 'instance', 'crm.db')
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    JSON_AS_ASCII = False
    # 本地开发默认开调试；部署时设置 FLASK_DEBUG=0
    DEBUG = os.environ.get('FLASK_DEBUG', '1') != '0'
