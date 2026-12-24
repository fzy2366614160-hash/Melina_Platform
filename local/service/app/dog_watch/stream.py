"""视频源读取：RTSP 实时流（后台线程 + 断线重连 + 只保留最新帧）与离线视频顺序抽帧。

- ``LiveStream``：给实时识别用。消费者慢时自动丢旧帧，永远拿到最新画面。
- ``iter_video``：给训练数据抽取用。按目标帧率顺序产出，不丢帧、不受实时节奏限制。

source 支持：``rtsp://...`` / ``http://...`` 地址、本地视频文件路径、本机摄像头序号（"0"）。
"""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass, field
from typing import Iterator, Optional, Union

os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from app.dog_watch.config import mask_url  # noqa: E402

_OPEN_TIMEOUT_MS = 8000
_READ_TIMEOUT_MS = 5000


@dataclass
class Frame:
    image: np.ndarray
    seq: int
    ts: float
    pos_sec: float


@dataclass
class StreamStats:
    source: str = ""
    connected: bool = False
    eof: bool = False
    width: int = 0
    height: int = 0
    fps_nominal: float = 0.0
    fps_measured: float = 0.0
    frames: int = 0
    reconnects: int = 0
    last_error: str = ""
    last_frame_ts: float = 0.0
    extra: dict = field(default_factory=dict)


def _is_network(source: str) -> bool:
    return "://" in source


def _is_device(source: str) -> bool:
    return source.isdigit()


def open_capture(source: str) -> cv2.VideoCapture:
    if _is_device(source):
        return cv2.VideoCapture(int(source))
    if _is_network(source):
        params = [
            cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, _OPEN_TIMEOUT_MS,
            cv2.CAP_PROP_READ_TIMEOUT_MSEC, _READ_TIMEOUT_MS,
        ]
        return cv2.VideoCapture(source, cv2.CAP_FFMPEG, params)
    if not os.path.isfile(source):
        raise FileNotFoundError(source)
    return cv2.VideoCapture(source)


def fit_width(img: np.ndarray, max_width: Optional[int]) -> np.ndarray:
    if not max_width or img.shape[1] <= max_width:
        return img
    h = int(round(img.shape[0] * max_width / img.shape[1]))
    return cv2.resize(img, (max_width, h), interpolation=cv2.INTER_AREA)


class LiveStream:
    """后台线程持续读流；``latest()`` / ``wait_next()`` 取最新帧。

    文件源默认按原始帧率节奏播放（模拟实时摄像机），读完即 eof；
    网络 / 设备源断开后指数退避重连，上限 ``reconnect_max_sec``。
    """

    def __init__(
        self,
        source: Union[str, int],
        *,
        realtime_file: bool = True,
        loop_file: bool = False,
        reconnect_max_sec: float = 30.0,
    ) -> None:
        self.source = str(source)
        self.realtime_file = realtime_file
        self.loop_file = loop_file
        self.reconnect_max_sec = reconnect_max_sec
        self.stats = StreamStats(source=mask_url(self.source))
        self._cond = threading.Condition()
        self._latest: Optional[Frame] = None
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._t0 = 0.0

    def __enter__(self) -> "LiveStream":
        self.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.stop()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._t0 = time.time()
        self._thread = threading.Thread(target=self._run, name="dogwatch-stream", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 3.0) -> None:
        self._stop.set()
        with self._cond:
            self._cond.notify_all()
        if self._thread:
            self._thread.join(timeout)

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def latest(self) -> Optional[Frame]:
        with self._cond:
            return self._latest

    def wait_next(self, after_seq: int = -1, timeout: float = 5.0) -> Optional[Frame]:
        deadline = time.time() + timeout
        with self._cond:
            while not self._stop.is_set():
                f = self._latest
                if f is not None and f.seq > after_seq:
                    return f
                if self.stats.eof:
                    return None
                remaining = deadline - time.time()
                if remaining <= 0:
                    return None
                self._cond.wait(remaining)
        return None

    def _publish(self, img: np.ndarray, pos_sec: float) -> None:
        now = time.time()
        st = self.stats
        if st.last_frame_ts:
            dt = now - st.last_frame_ts
            if dt > 0:
                inst = 1.0 / dt
                st.fps_measured = inst if st.fps_measured == 0 else st.fps_measured * 0.9 + inst * 0.1
        st.last_frame_ts = now
        st.frames += 1
        with self._cond:
            self._latest = Frame(image=img, seq=st.frames, ts=now, pos_sec=pos_sec)
            self._cond.notify_all()

    def _run(self) -> None:
        backoff = 1.0
        is_file = not (_is_network(self.source) or _is_device(self.source))
        while not self._stop.is_set():
            try:
                cap = open_capture(self.source)
            except Exception as exc:
                self.stats.last_error = repr(exc)
                cap = None
            if cap is None or not cap.isOpened():
                self.stats.connected = False
                self.stats.last_error = self.stats.last_error or "无法打开视频源"
                if is_file:
                    self.stats.eof = True
                    break
                self._sleep(backoff)
                backoff = min(backoff * 2, self.reconnect_max_sec)
                self.stats.reconnects += 1
                continue

            st = self.stats
            st.connected = True
            st.last_error = ""
            st.width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            st.height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            st.fps_nominal = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
            backoff = 1.0
            frame_interval = 1.0 / st.fps_nominal if (is_file and st.fps_nominal > 0) else 0.0
            play_t0 = time.time()
            idx = 0
            try:
                while not self._stop.is_set():
                    ok, img = cap.read()
                    if not ok or img is None:
                        break
                    pos = idx * frame_interval if frame_interval else time.time() - self._t0
                    idx += 1
                    if is_file and self.realtime_file and frame_interval:
                        wait = play_t0 + pos - time.time()
                        if wait > 0:
                            self._sleep(wait)
                    self._publish(img, pos)
            finally:
                cap.release()
                st.connected = False

            if self._stop.is_set():
                break
            if is_file:
                if self.loop_file:
                    continue
                st.eof = True
                with self._cond:
                    self._cond.notify_all()
                break
            st.last_error = "读流中断，准备重连"
            st.reconnects += 1
            self._sleep(backoff)
            backoff = min(backoff * 2, self.reconnect_max_sec)

    def _sleep(self, sec: float) -> None:
        self._stop.wait(max(0.0, sec))


def iter_video(
    path: str,
    *,
    sample_fps: Optional[float] = None,
    max_width: Optional[int] = None,
    start_sec: float = 0.0,
    end_sec: Optional[float] = None,
) -> Iterator[Frame]:
    """顺序读取视频文件，按 sample_fps 抽帧（None = 全部帧）。"""
    cap = open_capture(path)
    if not cap.isOpened():
        raise RuntimeError(f"无法打开视频：{path}")
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0) or 25.0
    step = 1.0 if not sample_fps or sample_fps >= fps else fps / float(sample_fps)
    if start_sec > 0:
        cap.set(cv2.CAP_PROP_POS_MSEC, start_sec * 1000.0)
    idx = int(round(start_sec * fps))
    next_take = float(idx)
    seq = 0
    try:
        while True:
            if idx + 1e-6 < next_take:
                if not cap.grab():
                    break
                idx += 1
                continue
            ok, img = cap.read()
            if not ok or img is None:
                break
            pos = idx / fps
            idx += 1
            if end_sec is not None and pos > end_sec:
                break
            next_take += step
            seq += 1
            yield Frame(image=fit_width(img, max_width), seq=seq, ts=time.time(), pos_sec=pos)
    finally:
        cap.release()


def video_meta(path: str) -> dict:
    cap = open_capture(path)
    try:
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        return {
            "width": int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
            "height": int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
            "fps": fps,
            "frames": n,
            "duration_sec": (n / fps) if fps > 0 else 0.0,
        }
    finally:
        cap.release()
