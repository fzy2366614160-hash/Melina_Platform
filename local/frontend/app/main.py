import os
import socket
import subprocess
import sys
import time
import threading
import traceback
import faulthandler
from typing import List, Optional

# 装了 torch 时必须先于 PySide2。顺序反了时，Windows 会在加载 c10.dll 时直接 WinError 1114，
# 之后同一进程里再 import 也救不回来。测试包可以不装 torch，这时跳过，Kokoro 朗读不可用。
try:
    import torch  # noqa: F401
except ImportError:
    pass

from PySide2.QtGui import QIcon
from PySide2.QtWidgets import QApplication

from app.common.backend_http_base import backend_http_base
from app.common.project_paths import repo_root
from app.shell.main_window import MainWindow


def _install_crash_logging(project_root: str) -> None:
    log_path = os.path.join(project_root, "local", "data", "desktop_crash.log")
    os.makedirs(os.path.dirname(log_path), exist_ok=True)

    def _append(msg: str) -> None:
        try:
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(msg + "\n")
        except Exception:
            pass

    try:
        fh = open(log_path, "a", encoding="utf-8")
        faulthandler.enable(file=fh, all_threads=True)
    except Exception:
        pass

    def _ex_hook(exc_type, exc, tb):
        _append("=== unhandled exception ===")
        _append("".join(traceback.format_exception(exc_type, exc, tb)))
        sys.__excepthook__(exc_type, exc, tb)

    sys.excepthook = _ex_hook

    if hasattr(threading, "excepthook"):
        def _thread_ex_hook(args):
            _append("=== thread exception ===")
            _append("".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)))
        threading.excepthook = _thread_ex_hook


def _is_port_listening(host: str, port: int) -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.25)
    try:
        return s.connect_ex((host, port)) == 0
    finally:
        s.close()


def _wait_for_backend_listen(
    host: str,
    port: int,
    *,
    timeout_sec: float = 25.0,
    proc: Optional[subprocess.Popen] = None,
) -> bool:
    """自启动后端后，等待端口可连；若子进程已退出则立即失败。"""
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        if proc is not None and proc.poll() is not None:
            code = proc.returncode
            print(
                f"[Main] 后端子进程已退出（exit={code}），端口未就绪。"
                " 常见原因：依赖缺失、app 导入失败、或 run.py 检测到端口占用。"
                " 请在项目根执行: python local/backend.py 查看终端报错。"
            )
            return False
        if _is_port_listening(host, port):
            return True
        time.sleep(0.08)
    print(
        f"[Main] 等待后端 {host}:{port} 就绪超时（{timeout_sec:.0f}s）。"
        " 桌面仍将启动；业务请求会直连本机后端，后端未就绪时这些请求会失败。"
    )
    return False


def _backend_interpreter() -> Optional[str]:
    """开发时用当前解释器。exe 不能把自己当成 python 再去跑 local/backend.py。"""
    from app.common.runtime_mode import is_frozen

    if not is_frozen():
        return sys.executable
    from shutil import which

    return which("python")


def _backend_listen() -> tuple:
    raw = os.getenv("LLM_BACKEND_URL", "").strip()
    host = "127.0.0.1"
    port = int(os.getenv("LLM_BACKEND_PORT", "8765") or "8765")
    if raw:
        tail = raw.rsplit("/", 1)[-1]
        if ":" in tail:
            host_part, port_part = tail.rsplit(":", 1)
            host = host_part or host
            try:
                port = int(port_part)
            except ValueError:
                pass
    return host, port


def _start_backend_process(project_root: str) -> Optional[subprocess.Popen]:
    backend_run = os.path.join(project_root, "local", "backend.py")
    interpreter = _backend_interpreter()
    if not os.path.isfile(backend_run) or not interpreter:
        print("[Main] 没有可用的 local/backend.py 或 python，跳过后端自启动。")
        return None
    host, port = _backend_listen()
    if _is_port_listening(host, port):
        print(f"[Main] 检测到本地后端已在运行：{host}:{port}，跳过自启动。")
        return None
    creationflags = 0
    if os.name == "nt":
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.Popen(
            [interpreter, backend_run],
            cwd=project_root,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
        )
        print(f"[Main] 已自启动后端进程，pid={proc.pid}")
        return proc
    except Exception as e:
        print(f"[Main] 后端自启动失败：{e}")
        return None


def _stop_backend_process(proc: Optional[subprocess.Popen]) -> None:
    if proc is None:
        return
    if proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=2)
        print(f"[Main] 已停止后端进程，pid={proc.pid}")
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def _prepare_qt() -> None:
    """必须在 QApplication 创建之前。系统缩放不是 100% 时，字号才会跟着变大。"""
    from PySide2.QtCore import Qt

    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    policy = getattr(Qt, "HighDpiScaleFactorRoundingPolicy", None)
    if policy is not None:
        QApplication.setHighDpiScaleFactorRoundingPolicy(policy.PassThrough)


def run_app() -> None:
    root = repo_root()
    _install_crash_logging(root)
    api_base = backend_http_base()
    print(f"[Main] 业务 API 基址: {api_base}（先向 Melina 确认账号，再直连本地后端）")
    _prepare_qt()
    app = QApplication(sys.argv)
    from app.common.shell_palette import install_dark_application

    install_dark_application(app)
    from app.common.project_paths import assets_dir

    icon_path = os.path.join(assets_dir(), "melina.ico")
    if os.path.isfile(icon_path):
        app.setWindowIcon(QIcon(icon_path))
    from app.common.app_update import offer_update
    from app.common.auth_gate import ensure_login, should_require_login

    if offer_update():
        sys.exit(0)

    host, port = _backend_listen()
    if not _is_port_listening(host, port):
        print(
            f"[Main] 本机 {host}:{port} 无本地后端。"
            " 请用 python local/run.py 一起启动本地前后端。"
        )

    if should_require_login() and not ensure_login():
        sys.exit(0)
    w = MainWindow(project_root=root)
    w.show()
    sys.exit(app.exec_())
