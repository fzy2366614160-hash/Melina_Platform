"""狗子监控：摄像机实时画面页。"""

from __future__ import annotations

import os
import time
from typing import List, Optional

from PySide2.QtCore import QRect, Qt
from PySide2.QtGui import QColor, QImage, QPainter
from PySide2.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.apps.dog_watch.camera_config import CameraSettings, load_camera, save_camera, snapshots_dir
from app.apps.dog_watch.camera_stream import CameraStreamThread
from app.common.typography import FONT_BODY, FONT_PAGE, FONT_XS, button_css, font, input_css, label_css
from app.common.workers import run_worker

_TEXT = "#E2E8F0"
_MUTED = "#94A3B8"
_OK = "#4ADE80"
_WARN = "#FBBF24"
_ERR = "#F87171"
_PANEL_BG = "#111827"
_INPUT_BG = "#0f172a"
_INPUT_BORDER = "#334155"
_PRIMARY = "#2563eb"


class VideoView(QWidget):
    """按比例缩放绘制最新一帧；无画面时显示提示文字。"""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._image: Optional[QImage] = None
        self._placeholder = "未连接摄像机"
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(320, 180)

    def set_image(self, img: QImage) -> None:
        self._image = img
        self.update()

    def set_placeholder(self, text: str) -> None:
        self._placeholder = text
        if self._image is None:
            self.update()

    def clear(self, text: str) -> None:
        self._image = None
        self._placeholder = text
        self.update()

    def paintEvent(self, event) -> None:  # noqa: ANN001
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#000000"))
        if self._image is None or self._image.isNull():
            p.setPen(QColor(_MUTED))
            p.setFont(font(FONT_BODY))
            p.drawText(self.rect(), Qt.AlignCenter, self._placeholder)
            return
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        iw, ih = self._image.width(), self._image.height()
        scale = min(self.width() / iw, self.height() / ih)
        w, h = int(iw * scale), int(ih * scale)
        target = QRect((self.width() - w) // 2, (self.height() - h) // 2, w, h)
        p.drawImage(target, self._image)


class DogWatchWindow(QWidget):
    def __init__(self, parent: Optional[QWidget] = None, *, embedded: bool = True) -> None:
        super().__init__(parent)
        self.setObjectName("DogWatchRoot")
        self._embedded = embedded
        self._settings: CameraSettings = load_camera()
        self._threads: List[CameraStreamThread] = []
        self._stream: Optional[CameraStreamThread] = None
        self._want_live = self._settings.configured
        self._build_ui()
        self._fill_form(self._settings)
        self._settings_panel.setVisible(not self._settings.configured)
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._shutdown)

    # ---------- UI ----------
    def _build_ui(self) -> None:
        self.setStyleSheet(
            f"#DogWatchRoot QComboBox, #DogWatchRoot QSpinBox {{ color:{_TEXT}; background:{_INPUT_BG}; "
            f"border:1px solid {_INPUT_BORDER}; border-radius:8px; padding:6px 10px; }}"
            f"#DogWatchRoot QComboBox QAbstractItemView {{ color:{_TEXT}; background:{_PANEL_BG}; "
            f"selection-background-color:{_PRIMARY}; }}"
            f"#DogWatchRoot #DogWatchSettings {{ background:{_PANEL_BG}; border:none; border-radius:10px; }}"
        )
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        header = QHBoxLayout()
        header.setSpacing(12)
        title = QLabel("狗子监控")
        title.setStyleSheet(label_css(FONT_PAGE, _TEXT, weight=600))
        header.addWidget(title)
        self._status = QLabel("未连接")
        self._status.setStyleSheet(label_css(FONT_XS, _MUTED))
        header.addWidget(self._status)
        header.addStretch(1)

        self._stream_combo = QComboBox()
        self._stream_combo.setFont(font(FONT_BODY))
        self._stream_combo.addItem("子码流（流畅）", "sub")
        self._stream_combo.addItem("主码流（高清）", "main")
        self._stream_combo.currentIndexChanged.connect(self._on_stream_changed)
        header.addWidget(self._stream_combo)

        self._btn_snapshot = self._make_button("截图")
        self._btn_snapshot.clicked.connect(self._on_snapshot)
        self._btn_connect = self._make_button("连接", primary=True)
        self._btn_connect.clicked.connect(self._on_toggle_connect)
        self._btn_settings = self._make_button("摄像机设置")
        self._btn_settings.clicked.connect(lambda: self._settings_panel.setVisible(not self._settings_panel.isVisible()))
        for b in (self._btn_snapshot, self._btn_connect, self._btn_settings):
            header.addWidget(b)
        root.addLayout(header)

        self._settings_panel = self._build_settings_panel()
        root.addWidget(self._settings_panel)

        self._view = VideoView()
        root.addWidget(self._view, 1)

        self._hint = QLabel("")
        self._hint.setStyleSheet(label_css(FONT_XS, _MUTED))
        self._hint.setTextInteractionFlags(Qt.TextSelectableByMouse)
        root.addWidget(self._hint)
        self._refresh_buttons()

    def _make_button(self, text: str, *, primary: bool = False) -> QPushButton:
        b = QPushButton(text)
        b.setCursor(Qt.PointingHandCursor)
        if primary:
            b.setStyleSheet(button_css(FONT_BODY, "#FFFFFF", bg=_PRIMARY, padding="8px 18px"))
        else:
            b.setStyleSheet(button_css(FONT_BODY, _TEXT, bg="#1e293b", padding="8px 16px"))
        return b

    def _make_input(self, placeholder: str = "", *, password: bool = False) -> QLineEdit:
        e = QLineEdit()
        e.setPlaceholderText(placeholder)
        e.setStyleSheet(input_css(FONT_BODY, _TEXT, _INPUT_BG, _INPUT_BORDER, padding="8px 10px"))
        if password:
            e.setEchoMode(QLineEdit.Password)
        return e

    def _form_label(self, text: str) -> QLabel:
        lb = QLabel(text)
        lb.setStyleSheet(label_css(FONT_BODY, _MUTED))
        return lb

    def _build_settings_panel(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("DogWatchSettings")
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(12)

        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)
        self._in_host = self._make_input("例如 192.168.31.56")
        self._in_port = QSpinBox()
        self._in_port.setRange(1, 65535)
        self._in_port.setFont(font(FONT_BODY))
        self._in_user = self._make_input("admin")
        self._in_pwd = self._make_input("设备管理密码", password=True)
        self._in_main = self._make_input("/stream1")
        self._in_sub = self._make_input("/stream2")

        grid.addWidget(self._form_label("IP 地址"), 0, 0)
        grid.addWidget(self._in_host, 0, 1)
        grid.addWidget(self._form_label("RTSP 端口"), 0, 2)
        grid.addWidget(self._in_port, 0, 3)
        grid.addWidget(self._form_label("用户名"), 1, 0)
        grid.addWidget(self._in_user, 1, 1)
        grid.addWidget(self._form_label("密码"), 1, 2)
        grid.addWidget(self._in_pwd, 1, 3)
        grid.addWidget(self._form_label("主码流路径"), 2, 0)
        grid.addWidget(self._in_main, 2, 1)
        grid.addWidget(self._form_label("子码流路径"), 2, 2)
        grid.addWidget(self._in_sub, 2, 3)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        lay.addLayout(grid)

        row = QHBoxLayout()
        tip = QLabel("密码是 TP-LINK 物联 App / 网页客户端里的设备管理密码，用户名一般是 admin。只保存在本机。")
        tip.setWordWrap(True)
        tip.setStyleSheet(label_css(FONT_XS, _MUTED))
        row.addWidget(tip, 1)
        btn_save = self._make_button("保存并连接", primary=True)
        btn_save.clicked.connect(self._on_save_settings)
        row.addWidget(btn_save)
        lay.addLayout(row)
        return panel

    def _fill_form(self, s: CameraSettings) -> None:
        self._in_host.setText(s.host or "192.168.31.56")
        self._in_port.setValue(int(s.port))
        self._in_user.setText(s.user)
        self._in_pwd.setText(s.password)
        self._in_main.setText(s.main_path)
        self._in_sub.setText(s.sub_path)

    def _read_form(self) -> CameraSettings:
        return CameraSettings(
            host=self._in_host.text().strip(),
            port=int(self._in_port.value()),
            user=self._in_user.text().strip(),
            password=self._in_pwd.text(),
            main_path=self._in_main.text().strip() or "/stream1",
            sub_path=self._in_sub.text().strip() or "/stream2",
        )

    # ---------- 读流 ----------
    def _current_stream(self) -> str:
        return str(self._stream_combo.currentData() or "sub")

    def _start(self) -> None:
        self._stop()
        if not self._settings.configured:
            self._settings_panel.setVisible(True)
            self._view.clear("请先填写摄像机 IP 和密码")
            return
        t = CameraStreamThread(self._settings.url(self._current_stream()))
        t.frame_ready.connect(self._view.set_image)
        t.status_changed.connect(self._on_status)
        self._stream = t
        run_worker(self._threads, t)
        self._view.clear("连接中…")
        self._refresh_buttons()

    def _stop(self) -> None:
        t, self._stream = self._stream, None
        if t is not None:
            try:
                t.frame_ready.disconnect(self._view.set_image)
                t.status_changed.disconnect(self._on_status)
            except (RuntimeError, TypeError):
                pass
            t.stop()
        self._refresh_buttons()

    def _shutdown(self) -> None:
        self._want_live = False
        self._stop()
        for t in list(self._threads):
            try:
                t.stop()
                t.wait(3000)
            except RuntimeError:
                pass

    def _refresh_buttons(self) -> None:
        live = self._stream is not None
        self._btn_connect.setText("断开" if live else "连接")
        self._btn_snapshot.setEnabled(live)

    # ---------- 事件 ----------
    def _on_status(self, st: dict) -> None:
        state = st.get("state")
        if state == "connecting":
            n = st.get("reconnects", 0)
            self._set_status("连接中…" + (f"（第 {n} 次重连）" if n else ""), _WARN)
            self._view.set_placeholder("连接中…")
        elif state == "live":
            fps = float(st.get("fps") or 0.0)
            self._set_status(f"● 实时  {st.get('width')}×{st.get('height')}  {fps:.1f} fps", _OK)
        elif state == "error":
            msg = str(st.get("message") or "连接失败")
            self._set_status(msg, _ERR)
            self._view.set_placeholder(msg)
        elif state == "snapshot":
            path = st.get("path")
            self._hint.setText(f"截图已保存：{path}" if path else "截图保存失败")
        elif state == "stopped" and self._stream is None:
            self._set_status("未连接", _MUTED)

    def _set_status(self, text: str, color: str) -> None:
        self._status.setText(text)
        self._status.setStyleSheet(label_css(FONT_XS, color))

    def _on_toggle_connect(self) -> None:
        if self._stream is not None:
            self._want_live = False
            self._stop()
            self._view.clear("已断开")
            self._set_status("未连接", _MUTED)
        else:
            self._want_live = True
            self._start()

    def _on_stream_changed(self, _idx: int) -> None:
        if self._stream is not None:
            self._start()

    def _on_save_settings(self) -> None:
        s = self._read_form()
        if not s.host:
            self._hint.setText("请填写摄像机 IP")
            return
        try:
            save_camera(s)
        except OSError as exc:
            self._hint.setText(f"保存失败：{exc}")
            return
        self._settings = s
        self._settings_panel.setVisible(False)
        self._hint.setText("已保存摄像机配置")
        self._want_live = True
        self._start()

    def _on_snapshot(self) -> None:
        if self._stream is None:
            return
        name = time.strftime("snapshot_%Y%m%d_%H%M%S.jpg")
        self._stream.request_snapshot(os.path.join(snapshots_dir(), name))

    def showEvent(self, event) -> None:  # noqa: ANN001
        super().showEvent(event)
        if self._want_live and self._stream is None:
            self._start()

    def hideEvent(self, event) -> None:  # noqa: ANN001
        super().hideEvent(event)
        self._stop()
