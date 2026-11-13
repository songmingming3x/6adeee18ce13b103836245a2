"""CRM 桌面版启动器（PyInstaller 入口）。

双击 App 后做的事：
1. 选一个可用端口（默认 5001，被占用就从 5002 往上找）；
2. 如果发现 5001 上已经跑着一个 CRM，就直接打开浏览器，不重复启动；
3. 起本地服务，等它就绪后自动打开浏览器；
4. 数据仍然放在 ~/Library/Application Support/CRM（或 %APPDATA%\\CRM），
   升级/重装代码包不会丢数据。

环境变量：
    CRM_PORT        指定端口
    CRM_NO_BROWSER  设为 1 时不自动打开浏览器（调试用）
"""

import os
import socket
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser

# 打包版用的是「嵌入式 Python」，它会启用 _pth 隔离模式，不自动把脚本所在目录
# 加进 sys.path；这里手动补上，保证能 import 到同目录的 app.py。
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

APP_TITLE = 'CRM 客户关系管理系统'
DEFAULT_PORT = 5001


def _alert_failure():
    log_path = os.path.join(_data_dir(), 'launcher.log')
    message = f'CRM 启动失败。\n\n详细日志：\n{log_path}'
    try:
        if sys.platform == 'darwin':
            os.system(
                "osascript -e 'display alert \"CRM 启动失败\" message "
                f"\"详细日志见 {log_path}\"'"
            )
        elif os.name == 'nt':
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, message, 'CRM 启动失败', 0x10)
    except Exception:
        pass


def _data_dir():
    try:
        from config import DATA_DIR
        return DATA_DIR
    except Exception:
        return os.path.expanduser('~/.crm')


def log(message):
    """窗口版 App 没有 stdout，日志写到数据目录，方便出问题时排查。"""
    line = f'[{time.strftime("%Y-%m-%d %H:%M:%S")}] {message}'
    try:
        os.makedirs(_data_dir(), exist_ok=True)
        with open(os.path.join(_data_dir(), 'launcher.log'), 'a', encoding='utf-8') as fh:
            fh.write(line + '\n')
    except Exception:
        pass
    try:
        print(line)
    except Exception:
        pass


def _ensure_streams():
    """窗口版 App（无终端）里 sys.stdout/stderr 是 None，werkzeug 的日志会报错。
    把它们接到数据目录下的 server.log。"""
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        os.makedirs(_data_dir(), exist_ok=True)
        target = open(os.path.join(_data_dir(), 'server.log'), 'a', buffering=1, encoding='utf-8')
    except Exception:
        target = open(os.devnull, 'w')
    if sys.stdout is None:
        sys.stdout = target
    if sys.stderr is None:
        sys.stderr = target


def port_free(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(('127.0.0.1', port))
        except OSError:
            return False
    return True


def looks_like_crm(port):
    """判断端口上跑的是不是本系统，避免把别人的服务当成自己。"""
    try:
        url = f'http://127.0.0.1:{port}/'
        with urllib.request.urlopen(url, timeout=1.5) as resp:
            if resp.status != 200:
                return False
            body = resp.read(4096).decode('utf-8', 'ignore')
            return 'CRM' in body or '客户' in body
    except Exception:
        return False


def open_browser_later(url, delay=1.0):
    def _open():
        time.sleep(delay)
        try:
            webbrowser.open(url)
        except Exception as exc:  # pragma: no cover - 环境相关
            log(f'打开浏览器失败: {exc}')

    threading.Thread(target=_open, daemon=True).start()


def choose_port():
    requested = os.environ.get('CRM_PORT')
    candidates = [int(requested)] if requested else []
    candidates += list(range(DEFAULT_PORT, DEFAULT_PORT + 20))

    # 已经有实例在跑：不再起第二个（同一个数据库开两个进程容易互相覆盖）
    for port in candidates:
        if not port_free(port) and looks_like_crm(port):
            log(f'检测到 {port} 端口已有 CRM 在运行，直接打开浏览器')
            webbrowser.open(f'http://127.0.0.1:{port}')
            return None

    for port in candidates:
        if port_free(port):
            return port
    raise RuntimeError('5001-5020 端口都被占用，无法启动')


def main():
    _ensure_streams()
    log('启动 CRM...')
    port = choose_port()
    if port is None:
        return 0

    # 关掉调试与重载器：打包版不能开 reloader，否则会重复起进程
    os.environ['FLASK_DEBUG'] = '0'

    from app import create_app

    application = create_app()

    from werkzeug.serving import make_server

    server = make_server('127.0.0.1', port, application, threaded=True)
    url = f'http://127.0.0.1:{port}'
    log(f'服务已启动: {url}  数据目录: {_data_dir()}')

    if os.environ.get('CRM_NO_BROWSER') != '1':
        open_browser_later(url)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log('收到中断信号，正在退出')
    finally:
        server.server_close()
        log('服务已停止')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception:
        log('启动失败:\n' + traceback.format_exc())
        # 打包版双击启动没有终端，出错时用系统弹窗告诉用户日志在哪
        _alert_failure()
        raise
