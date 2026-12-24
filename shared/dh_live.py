"""DH_Live：用音频能量驱动一张脸的口型帧。

本机引擎不依赖 torch。参考视频交给可选的 opencv 抽帧；
若环境变量 DH_LIVE_HOME 指向官方仓库，再转给那边的 demo_mini.py。
"""

from __future__ import annotations

import os
import struct
import wave
from typing import List

_STEP = 0.05


def envelope(path: str, step_sec: float = _STEP) -> List[float]:
    """每 step_sec 一个 0~1 的能量值。wav 用采样，其它格式用字节起伏。"""
    raw = str(path or "")
    if not raw or not os.path.isfile(raw):
        return []
    if raw.lower().endswith(".wav"):
        values = _wav_envelope(raw, step_sec)
        if values:
            return values
    return _byte_envelope(raw, step_sec)


def to_levels(values: List[float], steps: int = 8) -> List[int]:
    """能量映射到 0..steps-1，给画面选哪一张嘴。"""
    if steps < 2:
        steps = 2
    if not values:
        return []
    peak = max(values) or 1.0
    out: List[int] = []
    for value in values:
        level = int(round((value / peak) * (steps - 1)))
        out.append(max(0, min(steps - 1, level)))
    return out


def official_home() -> str:
    """官方仓库。环境变量优先，否则找本仓库上一级的 DH_live。"""
    env = os.getenv("DH_LIVE_HOME", "").strip()
    candidates = [env] if env else []
    project = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    parent = os.path.dirname(project)
    candidates.extend(
        [
            os.path.join(parent, "DH_live", "DH_live"),
            os.path.join(parent, "DH_live"),
        ]
    )
    for root in candidates:
        if root and os.path.isfile(os.path.join(root, "demo_mini.py")):
            return root
    return env


def checkpoint_dir(home: str = "") -> str:
    env = os.getenv("DH_LIVE_CHECKPOINT", "").strip()
    if env and _weights_ready(env):
        return env
    root = home or official_home()
    local = os.path.join(root, "checkpoint") if root else ""
    if local and _weights_ready(local):
        return local
    fallback = r"G:\BaiduNetdiskDownload\checkpoint"
    if _weights_ready(fallback):
        return fallback
    return local


def official_ready(home: str = "") -> bool:
    root = home or official_home()
    if not root or not os.path.isfile(os.path.join(root, "demo_mini.py")):
        return False
    return _weights_ready(os.path.join(root, "checkpoint"))


def attach_checkpoint(home: str = "") -> dict:
    """官方脚本只认仓库里的 checkpoint/。权重在别处时做目录联接，不复制文件。"""
    root = home or official_home()
    if not root:
        return {"ok": False, "error": "没有找到 DH_live"}
    local = os.path.join(root, "checkpoint")
    if _weights_ready(local):
        return {"ok": True, "checkpoint": local}
    external = checkpoint_dir(root)
    if not external or not _weights_ready(external) or os.path.abspath(external) == os.path.abspath(local):
        return {"ok": False, "error": "权重目录里没有 DINet_mini/epoch_40_new.pth"}
    if os.path.exists(local):
        return {"ok": False, "error": "仓库里已有 checkpoint，但缺少需要的权重"}
    import subprocess

    try:
        subprocess.run(["cmd", "/c", "mklink", "/J", local, external], check=True, capture_output=True, text=True)
    except (OSError, subprocess.CalledProcessError) as exc:
        detail = exc.stderr if isinstance(exc, subprocess.CalledProcessError) else str(exc)
        return {"ok": False, "error": f"权重没有接上：{detail}"}
    if not _weights_ready(local):
        return {"ok": False, "error": "目录联接已建立，但没有读到权重"}
    return {"ok": True, "checkpoint": local}


def sample_assets(home: str = "") -> str:
    root = home or official_home()
    if not root:
        return ""
    assets = os.path.join(root, "video_data", "000002", "assets")
    marker = os.path.join(assets, "combined_data.json.gz")
    return assets if os.path.isfile(marker) else ""


def _weights_ready(folder: str) -> bool:
    if not folder:
        return False
    return os.path.isfile(os.path.join(folder, "DINet_mini", "epoch_40_new.pth")) and os.path.isfile(
        os.path.join(folder, "lstm", "lstm_model_epoch_325.pkl")
    )


def sample_video(path: str, limit: int = 8) -> dict:
    """从参考视频里抽出由闭到张的若干帧。没有 opencv 时返回原因。"""
    try:
        import cv2
    except ImportError:
        return {"ok": False, "error": "未安装 opencv，参考视频暂时不能抽帧"}
    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        return {"ok": False, "error": "打不开这段视频"}
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    step = max(1, total // 40) if total else 1
    scored = []
    index = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if index % step == 0 and frame is not None:
            scored.append((float(_mouth_darkness(frame)), frame))
        index += 1
        if len(scored) >= 40:
            break
    cap.release()
    if not scored:
        return {"ok": False, "error": "视频里没有读到画面"}
    scored.sort(key=lambda item: item[0])
    picked = _spread(scored, max(2, limit))
    frames = []
    for _score, frame in picked:
        ok, buf = cv2.imencode(".png", frame)
        if ok:
            frames.append(buf.tobytes())
    if len(frames) < 2:
        return {"ok": False, "error": "抽出来的帧不够"}
    return {"ok": True, "frames": frames}


def engine_python() -> str:
    """跑官方脚本的解释器。DH_LIVE_PYTHON 指向 DH_live 自己的环境。"""
    import sys

    env = os.getenv("DH_LIVE_PYTHON", "").strip()
    if env and os.path.isfile(env):
        return env
    return sys.executable


def prepare_avatar(video: str, work_dir: str, timeout: int = 1200, on_step=None) -> dict:
    """上传的正脸视频 → 提取关键点 → 打包成 demo_mini 能用的形象。"""
    if not video or not os.path.isfile(video):
        return {"ok": False, "error": "找不到上传的视频"}
    linked = attach_checkpoint()
    if not linked.get("ok"):
        return {"ok": False, "error": str(linked.get("error") or "权重没有接上")}
    home = official_home()
    mini = os.path.join(home, "data_preparation_mini.py")
    web = os.path.join(home, "data_preparation_web.py")
    if not os.path.isfile(mini) or not os.path.isfile(web):
        return {"ok": False, "error": "DH_live 里没有形象准备脚本"}
    if not _which("ffmpeg"):
        return {"ok": False, "error": "没有 ffmpeg，视频处理不了"}
    os.makedirs(work_dir, exist_ok=True)
    py = engine_python()
    if on_step:
        on_step("extracting", "正在从视频里提取人脸")
    first = _run_script([py, mini, video, work_dir], home, timeout)
    if not first["ok"]:
        return {"ok": False, "error": "提取人脸失败：" + first["error"]}
    if on_step:
        on_step("packing", "正在打包数字人形象")
    second = _run_script([py, web, work_dir], home, timeout)
    assets = os.path.join(work_dir, "assets")
    marker = os.path.join(assets, "combined_data.json.gz")
    if not second["ok"] or not os.path.isfile(marker):
        return {"ok": False, "error": "打包形象失败：" + (second.get("error") or "没有生成形象包")}
    preview = os.path.join(work_dir, "preview.jpg")
    processed = os.path.join(work_dir, "data", "processed.mp4")
    if os.path.isfile(processed):
        _run_script(["ffmpeg", "-y", "-i", processed, "-frames:v", "1", preview], home, 60)
    return {"ok": True, "assets": assets, "preview": preview if os.path.isfile(preview) else ""}


def render_speech_frames(assets: str, wav: str, out_dir: str, timeout: int = 180) -> dict:
    """用已生成的形象和一段声音合成口型，并抽出给前端播放的画面。"""
    if not assets or not os.path.isfile(os.path.join(assets, "combined_data.json.gz")):
        return {"ok": False, "error": "还没有数字人形象"}
    if not wav or not os.path.isfile(wav):
        return {"ok": False, "error": "没有可合成的声音"}
    os.makedirs(out_dir, exist_ok=True)
    prepared = os.path.join(out_dir, "speech16k.wav")
    converted = _to_speech_wav(wav, prepared)
    if not converted.get("ok"):
        return converted
    video = os.path.join(out_dir, "speech.mp4")
    rendered = render_official(assets, prepared, video, timeout)
    if not rendered.get("ok"):
        return rendered
    frames_dir = os.path.join(out_dir, "frames")
    if os.path.isdir(frames_dir):
        import shutil

        shutil.rmtree(frames_dir, ignore_errors=True)
    os.makedirs(frames_dir, exist_ok=True)
    grabbed = _run_script(
        ["ffmpeg", "-y", "-i", video, "-vf", "fps=8", "-frames:v", "80", os.path.join(frames_dir, "f_%03d.jpg")],
        official_home(),
        90,
    )
    frames = _list_frames(frames_dir)
    if len(frames) < 2:
        return {"ok": False, "error": grabbed.get("error") or "口型视频没有抽出画面", "video": video}
    return {"ok": True, "video": video, "frames": frames}


def render_official(assets: str, wav: str, out_mp4: str, timeout: int = 180) -> dict:
    """调用官方仓库的 demo_mini.py。"""
    home = official_home()
    demo = os.path.join(home, "demo_mini.py") if home else ""
    if not demo or not os.path.isfile(demo):
        return {"ok": False, "error": "DH_live 里没有 demo_mini.py"}
    parent = os.path.dirname(out_mp4)
    if parent:
        os.makedirs(parent, exist_ok=True)
    proc = _run_script([engine_python(), demo, assets, wav, out_mp4], home, timeout)
    if not proc["ok"] or not os.path.isfile(out_mp4):
        return {"ok": False, "error": proc.get("error") or "官方合成失败"}
    return {"ok": True, "path": out_mp4}


def _run_script(cmd: list, cwd: str, timeout: int) -> dict:
    import subprocess

    try:
        proc = subprocess.run(
            cmd,
            cwd=cwd or None,
            timeout=max(10, int(timeout)),
            capture_output=True,
            text=True,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "处理超时"}
    except OSError as exc:
        return {"ok": False, "error": str(exc)}
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "执行失败")[-500:]
        if "No module named" in err or "ModuleNotFoundError" in err:
            err = "DH_live 的运行环境还没配好。请把 DH_LIVE_PYTHON 指到那套 Python。" + err
        return {"ok": False, "error": err}
    return {"ok": True, "output": (proc.stdout or "")[-500:]}


def _list_frames(folder: str) -> list:
    if not os.path.isdir(folder):
        return []
    names = [name for name in os.listdir(folder) if name.lower().endswith((".jpg", ".jpeg", ".png"))]
    names.sort()
    return [os.path.join(folder, name) for name in names]


def _to_speech_wav(src: str, dest: str) -> dict:
    if not _which("ffmpeg"):
        return {"ok": False, "error": "没有 ffmpeg，声音转不成数字人要的格式"}
    return _run_script(["ffmpeg", "-y", "-i", src, "-ac", "1", "-ar", "16000", dest], official_home() or ".", 60)


def _which(name: str) -> str:
    import shutil

    return shutil.which(name) or ""


def _mouth_darkness(frame) -> float:
    height, width = frame.shape[:2]
    y0, y1 = int(height * 0.55), int(height * 0.78)
    x0, x1 = int(width * 0.35), int(width * 0.65)
    crop = frame[y0:y1, x0:x1]
    if crop.size == 0:
        return 0.0
    return float(crop.mean())


def _spread(scored: list, limit: int) -> list:
    if len(scored) <= limit:
        return scored
    if limit <= 1:
        return [scored[0]]
    out = []
    last = len(scored) - 1
    for i in range(limit):
        out.append(scored[int(round(i * last / (limit - 1)))])
    return out


def _wav_envelope(path: str, step_sec: float) -> List[float]:
    try:
        with wave.open(path, "rb") as wf:
            rate = wf.getframerate() or 1
            width = wf.getsampwidth()
            channels = wf.getnchannels() or 1
            frames = wf.readframes(wf.getnframes())
    except (wave.Error, OSError):
        return []
    if width not in (1, 2) or not frames:
        return []
    step = max(1, int(rate * step_sec))
    values: List[float] = []
    sample_bytes = width * channels
    count = len(frames) // sample_bytes
    for start in range(0, count, step):
        chunk = frames[start * sample_bytes : (start + step) * sample_bytes]
        energy = 0.0
        n = 0
        if width == 2:
            usable = len(chunk) // 2
            for (sample,) in struct.iter_unpack("<h", chunk[: usable * 2]):
                energy += abs(sample)
                n += 1
        else:
            for byte in chunk:
                energy += abs(byte - 128)
                n += 1
        values.append((energy / n) if n else 0.0)
    return _normalize(values)


def _byte_envelope(path: str, step_sec: float) -> List[float]:
    try:
        with open(path, "rb") as fh:
            blob = fh.read()
    except OSError:
        return []
    if not blob:
        return []
    # 按大约 16kbps 切块，足够让嘴跟着句子起伏。
    chunk = max(200, int(16000 * step_sec / 8))
    values: List[float] = []
    for start in range(0, len(blob), chunk):
        piece = blob[start : start + chunk]
        avg = sum(piece) / len(piece)
        values.append(sum(abs(b - avg) for b in piece) / len(piece))
    return _normalize(values)


def _normalize(values: List[float]) -> List[float]:
    peak = max(values) if values else 0.0
    if peak <= 0:
        return [0.0 for _ in values]
    return [v / peak for v in values]
