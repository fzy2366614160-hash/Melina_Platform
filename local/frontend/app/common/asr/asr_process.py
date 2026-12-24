# -*- coding: utf-8 -*-
"""在桌面进程外保住本地 ASR runtime。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from typing import Any, Dict, Optional


class AsrWorkerClient:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: Optional[subprocess.Popen] = None

    def warm(self) -> str:
        result = self._request({"cmd": "warm"}, timeout=300)
        if not result.get("ok"):
            raise RuntimeError(str(result.get("error") or "本地模型加载失败"))
        return str(result.get("detail") or "已加载")

    def transcribe(self, wav_path: str, language: str = "en") -> Dict[str, Any]:
        result = self._request(
            {"cmd": "transcribe", "path": wav_path, "language": language},
            timeout=300,
        )
        result.setdefault("provider", "local")
        return result

    def _request(self, payload: Dict[str, Any], timeout: float) -> Dict[str, Any]:
        with self._lock:
            proc = self._ensure()
            try:
                proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
                proc.stdin.flush()
            except Exception as exc:  # noqa: BLE001
                self._stop()
                raise RuntimeError(f"本地 ASR 进程无法接收请求：{exc}") from exc
            line = self._readline(proc, timeout)
            if proc.poll() is not None and not line:
                self._stop()
                raise RuntimeError("本地 ASR 进程已退出。请在模型管理 → 多模态里重新加载。")
            if not line:
                self._stop()
                raise RuntimeError("本地 ASR 进程没有返回结果")
            try:
                data = json.loads(line)
            except json.JSONDecodeError as exc:
                raise RuntimeError(f"本地 ASR 返回无法解析：{line[:200]}") from exc
            if not isinstance(data, dict):
                raise RuntimeError("本地 ASR 返回格式错误")
            return data

    def _readline(self, proc: subprocess.Popen, timeout: float) -> str:
        holder: Dict[str, str] = {}

        def _read() -> None:
            if proc.stdout is None:
                return
            holder["line"] = proc.stdout.readline()

        thread = threading.Thread(target=_read, daemon=True)
        thread.start()
        thread.join(timeout)
        if thread.is_alive():
            self._stop()
            raise RuntimeError("本地 ASR 超时")
        return holder.get("line", "")

    def _ensure(self) -> subprocess.Popen:
        if self._proc is not None and self._proc.poll() is None:
            return self._proc
        worker = os.path.join(os.path.dirname(os.path.abspath(__file__)), "worker_main.py")
        root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
        env = os.environ.copy()
        env.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
        env.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
        prev = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = root if not prev else root + os.pathsep + prev
        self._proc = subprocess.Popen(
            [sys.executable, "-u", worker],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            bufsize=1,
            env=env,
        )
        return self._proc

    def _stop(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        try:
            proc.kill()
        except Exception:
            pass


_CLIENT: Optional[AsrWorkerClient] = None
_CLIENT_LOCK = threading.Lock()


def asr_client() -> AsrWorkerClient:
    global _CLIENT
    with _CLIENT_LOCK:
        if _CLIENT is None:
            _CLIENT = AsrWorkerClient()
        return _CLIENT
