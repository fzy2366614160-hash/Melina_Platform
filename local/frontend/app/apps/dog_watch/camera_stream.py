"""RTSP 读流线程：后台解码，按上限帧率把最新画面以 QImage 发给界面；断线自动重连。"""

from __future__ import annotations

import os
import time
from typing import Optional

from PySide2.QtCore import QThread, Signal
from PySide2.QtGui import QImage

_OPEN_TIMEOUT_MS = 8000
_READ_TIMEOUT_MS = 5000


class CameraStreamThread(QThread):
    frame_ready = Signal(QImage)
    status_changed = Signal(dict)

    def __init__(self, url: str, *, max_ui_fps: float = 15.0, parent=None) -> None:
        super().__init__(parent)
        self._url = url
        self._min_interval = 1.0 / max(1.0, max_ui_fps)
        self._stop = False
        self._snapshot_path: Optional[str] = None

    def stop(self) -> None:
        self._stop = True

    def request_snapshot(self, path: str) -> None:
        """下一帧以原始分辨率保存为 jpg（在读流线程里写盘，不占界面线程）。"""
        self._snapshot_path = path

    def _emit_status(self, state: str, **extra) -> None:
        self.status_changed.emit({"state": state, **extra})

    def _sleep(self, sec: float) -> None:
        end = time.time() + sec
        while not self._stop and time.time() < end:
            self.msleep(100)

    def run(self) -> None:
        os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")
        import cv2

        backoff = 1.0
        reconnects = 0
        while not self._stop:
            self._emit_status("connecting", reconnects=reconnects)
            cap = cv2.VideoCapture(
                self._url, cv2.CAP_FFMPEG,
                [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, _OPEN_TIMEOUT_MS, cv2.CAP_PROP_READ_TIMEOUT_MSEC, _READ_TIMEOUT_MS],
            )
            if not cap.isOpened():
                cap.release()
                self._emit_status("error", message="连接失败：检查 IP、密码、码流路径", reconnects=reconnects)
                self._sleep(backoff)
                backoff = min(backoff * 2, 30.0)
                reconnects += 1
                continue

            w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            nominal = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
            self._emit_status("live", width=w, height=h, fps=nominal, reconnects=reconnects)
            backoff = 1.0
            last_emit = 0.0
            frames = 0
            t_window = time.time()
            try:
                while not self._stop:
                    ok, img = cap.read()
                    if not ok or img is None:
                        break
                    frames += 1
                    if self._snapshot_path:
                        path, self._snapshot_path = self._snapshot_path, None
                        ok_w = cv2.imwrite(path, img)
                        self._emit_status("snapshot", path=path if ok_w else "", width=w, height=h)
                    now = time.time()
                    if now - t_window >= 2.0:
                        self._emit_status("live", width=w, height=h, fps=frames / (now - t_window), reconnects=reconnects)
                        frames, t_window = 0, now
                    if now - last_emit < self._min_interval:
                        continue
                    last_emit = now
                    rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
                    qimg = QImage(rgb.data, rgb.shape[1], rgb.shape[0], rgb.strides[0], QImage.Format_RGB888).copy()
                    self.frame_ready.emit(qimg)
            finally:
                cap.release()
            if self._stop:
                break
            reconnects += 1
            self._emit_status("error", message="画面中断，正在重连…", reconnects=reconnects)
            self._sleep(backoff)
            backoff = min(backoff * 2, 30.0)
        self._emit_status("stopped")
