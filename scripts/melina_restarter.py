"""一直看着 Melina 更新目录。收到新 exe 后替换；新程序起不来就回到旧程序。

可以单独放在 Melina.exe 旁边运行，不依赖 melina 源码包。

服务器用法（脚本、Melina.exe、data 在同一层）:
    python melina_restarter.py

仓库用法:
    python scripts/melina_restarter.py

环境变量:
    MELINA_EXE          当前 Melina.exe 路径
    MELINA_DATA_DIR     账号和更新目录，默认是脚本旁边的 data
    MELINA_HEALTH_URL   默认 http://127.0.0.1:80/health
    MELINA_RESTART_POLL 轮询秒数，默认 2
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from typing import Callable, Optional


def script_dir() -> str:
    return os.path.dirname(os.path.abspath(__file__))


def data_dir() -> str:
    env = os.getenv("MELINA_DATA_DIR", "").strip()
    if env:
        path = os.path.abspath(env)
    else:
        here = script_dir()
        beside_exe = os.path.join(here, "Melina.exe")
        sibling = os.path.join(here, "data")
        if os.path.isfile(beside_exe) or os.path.isdir(sibling):
            path = sibling
        else:
            path = os.path.join(os.path.dirname(here), "data")
    os.makedirs(path, exist_ok=True)
    return path


def current_exe() -> str:
    env = os.getenv("MELINA_EXE", "").strip()
    if env:
        return os.path.abspath(env)
    beside = os.path.join(script_dir(), "Melina.exe")
    if os.path.isfile(beside):
        return beside
    repo = os.path.dirname(script_dir())
    return os.path.join(repo, "dist", "MelinaServer", "Melina.exe")


def update_folder() -> str:
    folder = os.path.join(data_dir(), "melina-update")
    os.makedirs(folder, exist_ok=True)
    return folder


def pending_file() -> str:
    return os.path.join(update_folder(), "pending.json")


def incoming_exe() -> str:
    return os.path.join(update_folder(), "Melina.exe")


def health_url() -> str:
    return os.getenv("MELINA_HEALTH_URL", "http://127.0.0.1:80/health").strip()


def read_pending() -> dict:
    path = pending_file()
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def write_pending(payload: dict) -> None:
    path = pending_file()
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(temp, path)


def read_pid() -> Optional[int]:
    path = os.path.join(data_dir(), "melina.pid")
    try:
        text = open(path, encoding="utf-8").read().strip()
        return int(text)
    except (OSError, ValueError):
        return None


def stop_melina(pid: Optional[int] = None) -> None:
    target = pid if pid is not None else read_pid()
    if not target:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(target), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        return
    try:
        os.kill(target, 15)
    except OSError:
        return


def start_melina(exe: str) -> subprocess.Popen:
    folder = os.path.dirname(os.path.abspath(exe)) or os.getcwd()
    return subprocess.Popen([exe], cwd=folder)


def wait_healthy(url: str, timeout_sec: float = 25.0) -> bool:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as response:
                if int(response.status) == 200:
                    return True
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            time.sleep(0.4)
            continue
        time.sleep(0.4)
    return False


def apply_update(
    *,
    exe: Optional[str] = None,
    incoming: Optional[str] = None,
    health: Optional[str] = None,
    stopper: Callable[[], None] = stop_melina,
    starter: Callable[[str], object] = start_melina,
    checker: Callable[[str], bool] = wait_healthy,
) -> dict:
    target = os.path.abspath(exe or current_exe())
    source = os.path.abspath(incoming or incoming_exe())
    probe = health or health_url()
    if not os.path.isfile(source):
        return {"ok": False, "detail": "还没有新的 Melina.exe"}
    backup = target + ".bak"
    os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
    stopper()
    time.sleep(0.4)
    if os.path.isfile(target):
        shutil.copy2(target, backup)
    try:
        shutil.copy2(source, target)
    except OSError as exc:
        if os.path.isfile(backup):
            shutil.copy2(backup, target)
            starter(target)
        return {"ok": False, "rolled_back": True, "detail": f"替换失败，已回到旧程序：{exc}"}
    starter(target)
    if checker(probe):
        write_pending({"pending": False, "detail": "新程序已启动", "rolled_back": False})
        return {"ok": True, "rolled_back": False, "detail": "新程序已启动"}
    stopper()
    time.sleep(0.4)
    if os.path.isfile(backup):
        shutil.copy2(backup, target)
    starter(target)
    write_pending({"pending": False, "detail": "新程序没有起来，已回到旧程序", "rolled_back": True})
    return {"ok": False, "rolled_back": True, "detail": "新程序没有起来，已回到旧程序"}


def loop() -> None:
    poll = max(0.5, float(os.getenv("MELINA_RESTART_POLL", "2") or 2))
    print("[melina-restart] 正在等待管理员上传的新程序", flush=True)
    print("[melina-restart] 数据目录 " + data_dir(), flush=True)
    print("[melina-restart] 当前程序 " + current_exe(), flush=True)
    while True:
        pending = read_pending()
        if pending.get("pending") and os.path.isfile(incoming_exe()):
            result = apply_update()
            print("[melina-restart] " + str(result.get("detail") or result), flush=True)
        time.sleep(poll)


if __name__ == "__main__":
    loop()
