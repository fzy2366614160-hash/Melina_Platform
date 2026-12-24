"""数字人形象：上传视频后在本机跑 DH_live，生成可显示的形象。"""

from __future__ import annotations

import json
import os
import re
import threading
from typing import Any, Callable, Dict, Optional

_SAFE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
Runner = Callable[..., Dict[str, Any]]


class AvatarService:
    def __init__(self, root: str, runner: Optional[Runner] = None, speaker: Optional[Runner] = None) -> None:
        self.root = root
        self._runner = runner
        self._speaker = speaker
        self._lock = threading.Lock()
        self._running = False
        os.makedirs(root, exist_ok=True)

    def status(self, persona_id: str) -> Dict[str, Any]:
        pid = _safe_id(persona_id)
        if not pid:
            return {"persona_id": "", "status": "idle", "step": "", "error": "还没有选定人物", "ready": False, "has_preview": False}
        folder = self._folder(pid)
        data = _read_json(os.path.join(folder, "status.json"))
        ready = bool(data.get("ready")) and os.path.isfile(os.path.join(folder, "assets", "combined_data.json.gz"))
        return {
            "persona_id": _safe_id(persona_id),
            "status": str(data.get("status") or "idle"),
            "step": str(data.get("step") or ""),
            "error": str(data.get("error") or ""),
            "ready": ready,
            "has_preview": os.path.isfile(os.path.join(folder, "preview.jpg")),
        }

    def start(self, persona_id: str, video: bytes, suffix: str = ".mp4") -> Dict[str, Any]:
        pid = _safe_id(persona_id)
        if not pid:
            raise ValueError("还没有选定人物")
        if not video:
            raise ValueError("视频是空的")
        if len(video) > 200 * 1024 * 1024:
            raise ValueError("视频超过 200MB")
        ext = suffix if suffix in (".mp4", ".mov", ".avi", ".mkv") else ".mp4"
        with self._lock:
            if self._running:
                raise ValueError("已有一个形象正在生成，请等它结束")
            self._running = True
        folder = self._folder(pid)
        os.makedirs(folder, exist_ok=True)
        source = os.path.join(folder, "source" + ext)
        with open(source, "wb") as handle:
            handle.write(video)
        self._write(pid, status="queued", step="视频已收下，等待生成", error="", ready=False)
        threading.Thread(target=self._execute, args=(pid, source), name=f"avatar-{pid}", daemon=True).start()
        return self.status(pid)

    def preview_path(self, persona_id: str) -> str:
        path = os.path.join(self._folder(persona_id), "preview.jpg")
        if not os.path.isfile(path):
            raise ValueError("形象预览还没有")
        return path

    def speech_frame(self, persona_id: str, index: int) -> str:
        frames = _frames(self._folder(persona_id))
        if index < 0 or index >= len(frames):
            raise ValueError("没有这一帧")
        return frames[index]

    def render_speech(self, persona_id: str, wav: bytes) -> Dict[str, Any]:
        pid = _safe_id(persona_id)
        folder = self._folder(pid)
        assets = os.path.join(folder, "assets")
        if not os.path.isfile(os.path.join(assets, "combined_data.json.gz")):
            raise ValueError("先上传视频生成形象")
        if not wav:
            raise ValueError("没有声音")
        speech = os.path.join(folder, "speech")
        os.makedirs(speech, exist_ok=True)
        wav_path = os.path.join(speech, "line.wav")
        with open(wav_path, "wb") as handle:
            handle.write(wav)
        speaker = self._speaker or _default_speaker
        result = speaker(assets, wav_path, speech)
        if not result.get("ok"):
            raise ValueError(str(result.get("error") or "口型合成失败"))
        frames = _frames(folder)
        return {"ok": True, "frame_count": len(frames)}

    def _execute(self, persona_id: str, source: str) -> None:
        try:
            runner = self._runner or _default_runner

            def on_step(status: str, step: str) -> None:
                self._write(persona_id, status=status, step=step, error="", ready=False)

            result = runner(source, self._folder(persona_id), on_step=on_step)
            if not result.get("ok"):
                self._write(persona_id, status="failed", step="生成没有完成", error=str(result.get("error") or "生成失败"), ready=False)
                return
            self._write(persona_id, status="ready", step="数字人形象已生成", error="", ready=True)
        except Exception as exc:  # noqa: BLE001 — 生成失败要写回状态，不能让线程静默消失
            self._write(persona_id, status="failed", step="生成没有完成", error=str(exc) or "生成失败", ready=False)
        finally:
            with self._lock:
                self._running = False

    def _folder(self, persona_id: str) -> str:
        pid = _safe_id(persona_id)
        if not pid:
            raise ValueError("还没有选定人物")
        return os.path.join(self.root, pid)

    def _write(self, persona_id: str, **fields: Any) -> None:
        folder = self._folder(persona_id)
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "status.json")
        data = _read_json(path)
        data.update(fields)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False)


def _default_runner(video: str, work_dir: str, on_step=None) -> Dict[str, Any]:
    from app.agent.shared_modules import load

    return load("dh_live").prepare_avatar(video, work_dir, on_step=on_step)


def _default_speaker(assets: str, wav: str, out_dir: str) -> Dict[str, Any]:
    from app.agent.shared_modules import load

    return load("dh_live").render_speech_frames(assets, wav, out_dir)


def _frames(folder: str) -> list:
    speech = os.path.join(folder, "speech", "frames")
    if not os.path.isdir(speech):
        return []
    names = [name for name in os.listdir(speech) if name.lower().endswith((".jpg", ".jpeg", ".png"))]
    names.sort()
    return [os.path.join(speech, name) for name in names]


def _read_json(path: str) -> Dict[str, Any]:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _safe_id(persona_id: str) -> str:
    text = str(persona_id or "").strip()
    return text if _SAFE.match(text) else ""
