"""首页「模型与连接状态」面板。

展示 TTS / ASR(STT) / 外网连通性 的可用状态，并在组件仍在检测时持续显示
「检测中…」动画（loading 不会停转），检测完成才切到「正常 / 不可用」。

所有检测都在后台线程进行，不阻塞主线程，从而让「首次打开英文学习模块」先进入页面，
慢加载的检测项在此面板异步回显。
"""

from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css
import asyncio
from typing import Optional

from PySide2.QtCore import QThread, QTimer, Signal
from PySide2.QtWidgets import (
    QLabel,
    QFrame,
    QHBoxLayout,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.apps.english_learning import config as el_config

_BBC_RSS = "https://feeds.bbci.co.uk/news/rss.xml"


class _CheckWorker(QThread):
    """在后台线程依次检测 TTS / STT / 外网，逐项正确 emit 结果。"""

    result = Signal(str, bool, str)  # (检测项名称, 是否可用, 详情)

    def run(self) -> None:  # noqa: D401
        self._check_tts()
        self._check_stt()
        self._check_network()

    # ── TTS ──
    def _check_tts(self) -> None:
        name = "TTS 语音合成"
        try:
            engine = (el_config.get_tts_config() or {}).get("engine")
            if not engine:
                self.result.emit(name, False, "未配置发音引擎（设置 → 发音）")
                return
            if engine == "edge_tts":
                ok, detail = self._probe_edge_tts()
                self.result.emit(name, ok, detail)
            else:
                self.result.emit(name, True, f"引擎已配置：{engine}")
        except Exception as exc:  # noqa: BLE001
            self.result.emit(name, False, f"检测异常：{exc}")

    @staticmethod
    def _probe_edge_tts():
        try:
            import edge_tts

            voice = (el_config.get_tts_config() or {}).get("voice_en_us") or "en-US-AriaNeural"

            async def _probe() -> None:
                comm = edge_tts.Communicate("test", voice)
                async for _ in comm.stream():
                    break

            loop = asyncio.new_event_loop()
            try:
                loop.run_until_complete(asyncio.wait_for(_probe(), timeout=12))
                return True, f"edge-tts 可用（{voice}）"
            finally:
                loop.close()
        except Exception as exc:  # noqa: BLE001
            return False, f"edge-tts 连接失败：{exc}"

    # ── STT / ASR ──
    def _check_stt(self) -> None:
        name = "ASR 语音识别"
        try:
            from app.common.asr import probe_status

            status = probe_status()
            self.result.emit(name, bool(status.get("ok")), str(status.get("detail") or ""))
        except Exception as exc:  # noqa: BLE001
            self.result.emit(name, False, f"检测异常：{exc}")

    # ── 外网 ──
    def _check_network(self) -> None:
        name = "外网连接 (BBC)"
        try:
            import httpx

            resp = httpx.get(_BBC_RSS, timeout=12.0)
            if resp.status_code == 200 and resp.content:
                self.result.emit(name, True, f"已连通（{len(resp.content)} bytes）")
            else:
                self.result.emit(name, False, f"HTTP {resp.status_code}")
        except Exception as exc:  # noqa: BLE001
            self.result.emit(name, False, f"连接失败：{exc}")


class SystemStatusPanel(QFrame):
    """首页模型与连接状态面板。"""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setStyleSheet(
            "QFrame { background:#0f172a; border:1px solid #334155; border-radius:12px; }"
        )
        self._rows: dict = {}
        self._tick_i = 0

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)

        head = QLabel("模型与连接状态")
        head.setStyleSheet(label_css(FONT_BODY, "#e2e8f0", weight=800))
        lay.addWidget(head)

        sub = QLabel("首次加载较慢的检测项会在此异步回显，loading 持续转动直到检测完成。")
        sub.setStyleSheet(label_css(FONT_XS, "#64748b"))
        lay.addWidget(sub)

        for title in ("TTS 语音合成", "ASR 语音识别", "外网连接 (BBC)"):
            row = self._make_row(title)
            lay.addWidget(row)
            self._rows[title] = row

        lay.addStretch(1)

        self._worker = _CheckWorker()
        self._worker.result.connect(self._on_result)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

    def _make_row(self, title: str) -> QFrame:
        frame = QFrame()
        frame._title = title
        frame._done = False
        hl = QVBoxLayout(frame)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(2)

        top = QWidget()
        h = QHBoxLayout(top)
        h.setContentsMargins(0, 0, 0, 0)
        name = QLabel(title)
        name.setStyleSheet(label_css(FONT_XS, "#cbd5e1"))
        status = QLabel("检测中…")
        status.setStyleSheet(label_css(FONT_XS, "#fbbf24", weight=700))
        h.addWidget(name)
        h.addStretch(1)
        h.addWidget(status)

        detail = QLabel("")
        detail.setWordWrap(True)
        detail.setStyleSheet(label_css(FONT_XS, "#64748b"))

        hl.addWidget(top)
        hl.addWidget(detail)

        frame._status = status
        frame._detail = detail
        return frame

    def start(self) -> None:
        """开始异步检测（可重复调用，会重置并重启）。"""
        if self._worker.isRunning():
            return
        for row in self._rows.values():
            row._done = False
            row._status.setText("检测中…")
            row._status.setStyleSheet(label_css(FONT_XS, "#fbbf24", weight=700))
            row._detail.setText("")
        self._tick_i = 0
        self._timer.start(400)
        self._worker.start()

    def _tick(self) -> None:
        self._tick_i = (self._tick_i + 1) % 4
        dots = "." * self._tick_i
        for row in self._rows.values():
            if not row._done:
                row._status.setText("检测中" + dots)

    def _on_result(self, name: str, ok: bool, detail: str) -> None:
        row = self._rows.get(name)
        if row is None:
            return
        row._done = True
        row._status.setText("正常" if ok else "不可用")
        color = "#22c55e" if ok else "#ef4444"
        row._status.setStyleSheet(f"font-size:" + str(FONT_XS) + "px; font-weight:700; color:{color};")
        row._detail.setText(detail)
        if all(r._done for r in self._rows.values()):
            self._timer.stop()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        if self._worker.isRunning():
            self._worker.quit()
            self._worker.wait(2000)
        super().closeEvent(event)
