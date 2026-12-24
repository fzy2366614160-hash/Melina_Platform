"""口语练习面板。

显示口语题 → 用户录音 → AI 评分。
"""

from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css
import threading
from typing import Optional

from PySide2.QtCore import Signal
from PySide2.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)


class SpeakingPanel(QWidget):
    """口语练习：口语题 → 录音 → 评分。"""

    practice_done = Signal(str, float)
    _asr_ready = Signal(str, str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._topic = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)

        title = QLabel("口语练习")
        title.setStyleSheet(label_css(FONT_BODY, "#60a5fa"))
        root.addWidget(title)

        self._topic_label = QLabel("今日口语题：未生成")
        self._topic_label.setStyleSheet(label_css(FONT_XS, "#e2e8f0", extra="padding:8px background:#0f172a border-radius:6px"))
        self._topic_label.setWordWrap(True)
        root.addWidget(self._topic_label)

        btn_row = QHBoxLayout()
        self._btn_record = QPushButton("开始录音")
        self._btn_stop = QPushButton("停止录音")
        self._btn_stop.setEnabled(False)
        self._btn_eval = QPushButton("AI 评分")
        self._btn_eval.setEnabled(False)
        for btn in (self._btn_record, self._btn_stop, self._btn_eval):
            btn.setStyleSheet("QPushButton { background:#2563eb; color:white; border:none; border-radius:5px; padding:6px; }"
                              "QPushButton:disabled { background:#334155; }")
        btn_row.addWidget(self._btn_record)
        btn_row.addWidget(self._btn_stop)
        btn_row.addWidget(self._btn_eval)
        root.addLayout(btn_row)

        self._status = QLabel("准备就绪")
        self._status.setStyleSheet("color:#94a3b8;")
        root.addWidget(self._status)

        self._transcript = QTextEdit()
        self._transcript.setPlaceholderText("录音转写文本将显示在此处（也可手动输入）…")
        self._transcript.setStyleSheet("QTextEdit { background:#0f172a; color:#e2e8f0; border:1px solid #334155; border-radius:6px; }")
        root.addWidget(self._transcript, 1)

        self._feedback = QTextBrowser()
        self._feedback.setStyleSheet("QTextBrowser { background:#0b1220; color:#e2e8f0; border:1px solid #334155; border-radius:6px; }")
        self._feedback.setFixedHeight(150)
        root.addWidget(self._feedback)

        self._btn_record.clicked.connect(self._start_record)
        self._btn_stop.clicked.connect(self._stop_record)
        self._btn_eval.clicked.connect(self._evaluate)
        self._asr_ready.connect(self._on_asr)

    def set_topic(self, topic: str) -> None:
        self._topic = topic
        self._topic_label.setText(f"今日口语题：\n{topic}" if topic else "今日口语题：未生成")

    def _start_record(self) -> None:
        """开始录音（调用小窗口 recorder）。"""
        try:
            from app.apps.english_mini.recorder import AudioRecorder
            self._recorder = AudioRecorder()
            self._recorder.start()
            self._status.setText("录音中…")
            self._btn_record.setEnabled(False)
            self._btn_stop.setEnabled(True)
        except ImportError:
            self._status.setText("录音模块未就绪，请手动输入文本进行评分")
        except Exception as e:
            self._status.setText(f"录音失败: {e}")

    def _stop_record(self) -> None:
        """停止录音并尝试 ASR 转写。"""
        path = ""
        try:
            if hasattr(self, "_recorder"):
                path = self._recorder.stop() or ""
                self._status.setText(f"录音已保存: {path}")
                self._btn_eval.setEnabled(True)
        except Exception as e:
            self._status.setText(f"停止失败: {e}")
        finally:
            self._btn_record.setEnabled(True)
            self._btn_stop.setEnabled(False)

        if path:
            self._status.setText("正在转写…")
            threading.Thread(target=self._run_asr, args=(path,), daemon=True).start()

    def _run_asr(self, path: str) -> None:
        try:
            from app.common.asr import transcribe_wav

            result = transcribe_wav(path)
            text = str(result.get("text", "") or "").strip() if result.get("ok") else ""
            err = "" if text else str(result.get("error") or "转写失败，请手动输入文本后评分")
        except Exception as exc:  # noqa: BLE001
            text, err = "", f"转写异常：{exc}（可手动输入）"
        self._asr_ready.emit(text, err)

    def _on_asr(self, text: str, err: str) -> None:
        if text:
            self._transcript.setPlainText(text)
            self._status.setText("转写完成，可点击 AI 评分")
        else:
            self._status.setText(err or "转写失败，请手动输入文本后评分")

    def _evaluate(self) -> None:
        text = self._transcript.toPlainText().strip()
        if not text:
            QMessageBox.warning(self, "口语评分", "请输入或粘贴录音转写文本")
            return
        try:
            from app.apps.english_learning.ai_analyzer import evaluate_speaking
            result = evaluate_speaking(text, self._topic)
            scores = result.get("scores", {})
            overall = result.get("overall", 0)
            feedback = result.get("feedback", "")
            suggestions = result.get("suggestions", [])
            html = f"<h3>综合评分: {overall}/10</h3>"
            html += "<table>"
            for k, v in scores.items():
                html += f"<tr><td style='color:#94a3b8'>{k}</td><td>: {v}/10</td></tr>"
            html += "</table>"
            html += f"<p>{feedback}</p>"
            if suggestions:
                html += "<p><b>改进建议:</b><ul>"
                for s in suggestions:
                    html += f"<li>{s}</li>"
                html += "</ul></p>"
            self._feedback.setHtml(html)
            self.practice_done.emit("speaking", float(overall) * 10)
        except Exception as e:
            self._feedback.append(f"<span style='color:#ef4444'>评分失败: {e}</span>")
