"""英语学习设置面板：划词 / 截图 / 录音 / 录屏等开关与热键展示。"""

from __future__ import annotations

from app.common.typography import FONT_BODY, FONT_EMPH, FONT_H2, FONT_H3, FONT_PAGE, FONT_XS, label_css
from typing import Any, Dict, Optional

from PySide2.QtCore import Signal
from PySide2.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.apps.english_learning import config as el_config


class SettingsPanel(QWidget):
    """功能开关与热键配置。"""

    features_changed = Signal(dict)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._build_ui()
        self.reload()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        title = QLabel("设置")
        title.setStyleSheet(label_css(FONT_PAGE, "#F8FAFC", weight=800, extra="background:transparent"))
        root.addWidget(title)

        tip = QLabel("开启后可在主应用与草稿纸小窗英语助手中使用对应能力。")
        tip.setWordWrap(True)
        tip.setStyleSheet(label_css(FONT_BODY, "#94A3B8", extra="background:transparent"))
        root.addWidget(tip)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("QScrollArea { border:none; background:transparent; }")
        body = QWidget()
        body.setStyleSheet("background:transparent;")
        form = QFormLayout(body)
        form.setSpacing(10)

        self._chk_selector = QCheckBox("划词监听（复制英文触发查词）")
        self._chk_screenshot = QCheckBox("截图翻译")
        self._chk_audio = QCheckBox("录音")
        self._chk_screen = QCheckBox("录屏")
        self._chk_camera = QCheckBox("录屏前预启动摄像头")
        for chk in (
            self._chk_selector,
            self._chk_screenshot,
            self._chk_audio,
            self._chk_screen,
            self._chk_camera,
        ):
            chk.setStyleSheet(
                "QCheckBox { background:transparent; color:#E2E8F0; font-size:" + str(FONT_BODY) + "px; spacing:8px; }"
            )
            form.addRow(chk)

        form.addRow(self._sep("热键（展示，修改需保存）"))
        self._hk_fields: Dict[str, QLineEdit] = {}
        for key, label in (
            ("enable_selector", "划词"),
            ("screenshot_translate", "截图翻译"),
            ("record_audio", "录音"),
            ("record_screen", "录屏"),
            ("toggle_mini_window", "英语小窗"),
        ):
            ed = QLineEdit()
            ed.setStyleSheet(
                "QLineEdit { background:transparent; color:#e2e8f0; border:1px solid #334155; "
                "border-radius:6px; padding:6px 8px; font-size:" + str(FONT_EMPH) + "px; }"
            )
            self._hk_fields[key] = ed
            form.addRow(QLabel(label), ed)

        scroll.setWidget(body)
        root.addWidget(scroll, 1)

        row = QHBoxLayout()
        row.addStretch(1)
        btn = QPushButton("保存设置")
        btn.setStyleSheet(
            "QPushButton { background:#2563eb; color:white; border:none; border-radius:8px; "
            "padding:8px 16px; font-size:" + str(FONT_EMPH) + "px; font-weight:700; }"
            "QPushButton:hover { background:#1d4ed8; }"
        )
        btn.clicked.connect(self._save)
        row.addWidget(btn)
        root.addLayout(row)

        self._status = QLabel("")
        self._status.setStyleSheet(label_css(FONT_BODY, "#64748B", extra="background:transparent"))
        root.addWidget(self._status)

    @staticmethod
    def _sep(text: str) -> QLabel:
        lab = QLabel(text)
        lab.setStyleSheet(label_css(FONT_BODY, "#64748B", weight=700, extra="background:transparent"))
        return lab

    def reload(self) -> None:
        cfg = el_config.load_config()
        feat = cfg.get("features") if isinstance(cfg.get("features"), dict) else {}
        self._chk_selector.setChecked(bool(feat.get("word_selection", True)))
        self._chk_screenshot.setChecked(bool(feat.get("screenshot", True)))
        self._chk_audio.setChecked(bool(feat.get("audio_record", True)))
        self._chk_screen.setChecked(bool(feat.get("screen_record", True)))
        self._chk_camera.setChecked(bool(feat.get("camera", False)))

        hotkeys = cfg.get("hotkeys") if isinstance(cfg.get("hotkeys"), dict) else {}
        for key, ed in self._hk_fields.items():
            ed.setText(str(hotkeys.get(key, "") or ""))

        rec = cfg.get("recorder") if isinstance(cfg.get("recorder"), dict) else {}
        if "prestart_camera" in rec:
            self._chk_camera.setChecked(bool(rec.get("prestart_camera")))

    def _save(self) -> None:
        try:
            cfg = el_config.load_config()
            cfg["features"] = {
                "word_selection": self._chk_selector.isChecked(),
                "screenshot": self._chk_screenshot.isChecked(),
                "audio_record": self._chk_audio.isChecked(),
                "screen_record": self._chk_screen.isChecked(),
                "camera": self._chk_camera.isChecked(),
            }
            hk = dict(cfg.get("hotkeys") or {})
            for key, ed in self._hk_fields.items():
                text = ed.text().strip()
                if text:
                    hk[key] = text
            cfg["hotkeys"] = hk
            rec = dict(cfg.get("recorder") or {})
            rec["prestart_camera"] = self._chk_camera.isChecked()
            cfg["recorder"] = rec
            el_config.save_config(cfg)
            self._status.setText("已保存")
            self.features_changed.emit(dict(cfg["features"]))
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, "设置", f"保存失败：{e}")

    def current_features(self) -> Dict[str, Any]:
        cfg = el_config.load_config()
        feat = cfg.get("features") if isinstance(cfg.get("features"), dict) else {}
        return {
            "word_selection": bool(feat.get("word_selection", True)),
            "screenshot": bool(feat.get("screenshot", True)),
            "audio_record": bool(feat.get("audio_record", True)),
            "screen_record": bool(feat.get("screen_record", True)),
            "camera": bool(feat.get("camera", False)),
        }
