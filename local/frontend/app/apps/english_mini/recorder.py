"""录音录屏模块（含视频预启动机制）。

录音：sounddevice + soundfile
录屏：mss 帧捕获 + 视频编码
视频预启动：录屏前可选启动摄像头预览（画中画合成）
"""

from __future__ import annotations

import os
import threading
import time
from typing import Optional

from PySide2.QtCore import QObject, Signal


def _recordings_dir() -> str:
    from app.common.data_paths import app_data_path, resolve_data_directory

    data_dir = resolve_data_directory()
    d = app_data_path(data_dir, "english_learning", "recordings")
    os.makedirs(d, exist_ok=True)
    return d


class AudioRecorder(QObject):
    """录音器。"""

    finished = Signal(str)  # 保存路径
    error = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._stream = None
        self._frames: list = []
        self._recording = False
        self._thread: Optional[threading.Thread] = None
        self._samplerate = 44100

    def start(self) -> bool:
        try:
            import sounddevice as sd
            import numpy as np
        except ImportError:
            self.error.emit("录音依赖未安装: pip install sounddevice soundfile")
            return False

        self._frames = []
        self._recording = True

        def callback(indata, frames, time_info, status):
            if self._recording:
                self._frames.append(indata.copy())

        try:
            self._stream = sd.InputStream(
                samplerate=self._samplerate, channels=1, dtype="float32", callback=callback
            )
            self._stream.start()
            return True
        except Exception as e:
            self.error.emit(f"录音启动失败: {e}")
            self._recording = False
            return False

    def stop(self) -> str:
        self._recording = False
        if self._stream:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None

        if not self._frames:
            self.error.emit("无录音数据")
            return ""

        try:
            import numpy as np
            import soundfile as sf

            audio = np.concatenate(self._frames, axis=0)
            filename = f"rec_{time.strftime('%Y%m%d_%H%M%S')}.wav"
            path = os.path.join(_recordings_dir(), filename)
            sf.write(path, audio, self._samplerate)
            self.finished.emit(path)
            return path
        except Exception as e:
            self.error.emit(f"保存失败: {e}")
            return ""


class ScreenRecorder(QObject):
    """录屏器（mss 帧捕获）。"""

    finished = Signal(str)
    error = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._recording = False
        self._thread: Optional[threading.Thread] = None
        self._output_path = ""
        self._fps = 15

    def start(self, fps: int = 15) -> bool:
        try:
            import mss  # noqa: F401
        except ImportError:
            self.error.emit("录屏依赖未安装: pip install mss imageio-ffmpeg")
            return False

        self._fps = fps
        self._recording = True
        self._thread = threading.Thread(target=self._record_loop, daemon=True)
        self._thread.start()
        return True

    def _record_loop(self) -> None:
        try:
            import mss
            import numpy as np
            import imageio.v2 as imageio

            sct = mss.mss()
            monitor = sct.monitors[1]  # 主显示器
            frames: list = []
            interval = 1.0 / self._fps

            while self._recording:
                t0 = time.time()
                img = np.array(sct.grab(monitor))
                # BGRA -> RGB
                frames.append(img[:, :, :3])
                elapsed = time.time() - t0
                if elapsed < interval:
                    time.sleep(interval - elapsed)

            if not frames:
                self.error.emit("无录屏数据")
                return

            filename = f"screen_{time.strftime('%Y%m%d_%H%M%S')}.mp4"
            self._output_path = os.path.join(_recordings_dir(), filename)
            writer = imageio.get_writer(self._output_path, fps=self._fps, codec="libx264")
            for f in frames:
                writer.append_data(f)
            writer.close()
            self.finished.emit(self._output_path)
        except Exception as e:
            self.error.emit(f"录屏失败: {e}")

    def stop(self) -> str:
        self._recording = False
        if self._thread:
            self._thread.join(timeout=5)
            self._thread = None
        return self._output_path


class CameraPreviewManager(QObject):
    """摄像头预启动管理器。

    录屏前启动摄像头预览，可配置为画中画合成。
    """

    started = Signal()
    stopped = Signal()
    error = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._view = None
        self._active = False

    def start_preview(self, position: str = "top-right") -> bool:
        """启动摄像头预览。

        Args:
            position: 'top-right' / 'bottom-right' / 'hidden'
        """
        try:
            from PySide2.QtMultimedia import QCamera, QCameraInfo
            from PySide2.QtMultimediaWidgets import QCameraViewfinder
        except ImportError:
            self.error.emit("摄像头模块未安装（PySide2.QtMultimedia）")
            return False

        if self._active:
            return True

        if position == "hidden":
            self._active = True
            return True

        try:
            from PySide2.QtCore import Qt
            from PySide2.QtWidgets import QWidget

            self._view = QCameraViewfinder()
            self._view.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
            self._view.setFixedSize(240, 180)

            cameras = QCameraInfo.availableCameras()
            if not cameras:
                self.error.emit("未检测到摄像头")
                return False

            self._camera = QCamera(cameras[0])
            self._camera.setViewfinder(self._view)
            self._camera.start()

            # 定位
            from PySide2.QtGui import QGuiApplication

            screen = QGuiApplication.primaryScreen().geometry()
            if position == "top-right":
                self._view.move(screen.width() - 260, 20)
            elif position == "bottom-right":
                self._view.move(screen.width() - 260, screen.height() - 200)
            self._view.show()
            self._active = True
            self.started.emit()
            return True
        except Exception as e:
            self.error.emit(f"摄像头启动失败: {e}")
            return False

    def stop_preview(self) -> None:
        if not self._active:
            return
        try:
            if hasattr(self, "_camera") and self._camera:
                self._camera.stop()
                self._camera = None
            if self._view:
                self._view.close()
                self._view = None
        except Exception:
            pass
        self._active = False
        self.stopped.emit()

    @property
    def active(self) -> bool:
        return self._active
