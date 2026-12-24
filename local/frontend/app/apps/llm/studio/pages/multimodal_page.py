"""多模态模型：前端本地 ASR，以及远端 ASR / 生图接口登记。"""

from __future__ import annotations

import threading

from PySide2.QtCore import Signal
from PySide2.QtWidgets import (
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.apps.llm.studio.context import StudioContext
from app.common.asr.local_runtime import supported_local_models
from app.common.multimodal_store import asr_settings, image_settings, load_catalog, save_catalog


class MultimodalModelsPage(QWidget):
    """模型管理里的多模态目录。ASR runtime 在前端进程，生图只登记远端。"""

    _note = Signal(str)

    def __init__(self, ctx: StudioContext, parent=None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self.setObjectName("StudioPage")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._note.connect(self._set_status)
        self._busy = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(12)

        title = QLabel("多模态模型")
        title.setObjectName("StudioTitle")
        lay.addWidget(title)
        intro = QLabel(
            "语音识别的 runtime 在这台前端电脑的桌面进程里，录音不经过后端。"
            "同一页可以改成远端 API。生图不在本机加载。"
        )
        intro.setWordWrap(True)
        intro.setObjectName("StudioMuted")
        lay.addWidget(intro)

        lay.addWidget(QLabel("语音识别（ASR）"))
        asr_form = QFormLayout()
        self._asr_provider = QComboBox()
        self._asr_provider.addItem("前端本地", "local")
        self._asr_provider.addItem("远端 API", "remote")
        self._asr_provider.currentIndexChanged.connect(self._sync_asr_mode)
        self._local_model = QComboBox()
        for name in supported_local_models():
            self._local_model.addItem(name, name)
        self._device = QComboBox()
        self._device.addItem("CPU", "cpu")
        self._device.addItem("CUDA", "cuda")
        self._compute = QComboBox()
        self._compute.addItem("int8", "int8")
        self._compute.addItem("float32", "float32")
        self._remote_url = self._line("https://api.openai.com/v1")
        self._remote_key = self._line("远端 ASR 的 API Key")
        self._remote_model = self._line("whisper-1")
        asr_form.addRow("运行位置", self._asr_provider)
        asr_form.addRow("本地模型", self._local_model)
        asr_form.addRow("设备", self._device)
        asr_form.addRow("精度", self._compute)
        asr_form.addRow("远端地址", self._remote_url)
        asr_form.addRow("远端密钥", self._remote_key)
        asr_form.addRow("远端模型", self._remote_model)
        lay.addLayout(asr_form)

        asr_btns = QHBoxLayout()
        self._btn_probe = QPushButton("检测状态")
        self._btn_probe.setObjectName("StudioGhostBtn")
        self._btn_probe.clicked.connect(self._probe)
        self._btn_warm = QPushButton("下载并加载")
        self._btn_warm.setObjectName("StudioGhostBtn")
        self._btn_warm.clicked.connect(self._warm)
        asr_btns.addWidget(self._btn_probe)
        asr_btns.addWidget(self._btn_warm)
        asr_btns.addStretch(1)
        lay.addLayout(asr_btns)

        lay.addWidget(QLabel("图像生成 / 编辑"))
        image_note = QLabel(
            "本机不部署扩散模型。这里只保存远端接口，出图调用尚未接到这条配置。"
        )
        image_note.setWordWrap(True)
        image_note.setObjectName("StudioMuted")
        lay.addWidget(image_note)
        image_form = QFormLayout()
        self._image_url = self._line("图像接口的 base_url")
        self._image_key = self._line("图像接口的 API Key")
        self._image_model = self._line("例如 qwen-image")
        image_form.addRow("接口地址", self._image_url)
        image_form.addRow("API 密钥", self._image_key)
        image_form.addRow("模型 ID", self._image_model)
        lay.addLayout(image_form)

        self._btn_save = QPushButton("保存多模态配置")
        self._btn_save.setObjectName("StudioPrimaryBtn")
        self._btn_save.clicked.connect(self._save)
        lay.addWidget(self._btn_save)

        self._status = QLabel("")
        self._status.setWordWrap(True)
        self._status.setObjectName("StudioMuted")
        lay.addWidget(self._status)
        lay.addStretch(1)

        scroll.setWidget(inner)
        outer.addWidget(scroll, 1)
        self._load_form()

    def _line(self, placeholder: str) -> QLineEdit:
        box = QLineEdit()
        box.setPlaceholderText(placeholder)
        box.setMinimumHeight(46)
        box.setClearButtonEnabled(True)
        return box

    def _combo_height(self, box: QComboBox) -> None:
        box.setMinimumHeight(46)

    def _load_form(self) -> None:
        asr = asr_settings()
        idx = self._asr_provider.findData(asr["provider"])
        self._asr_provider.setCurrentIndex(idx if idx >= 0 else 0)
        local = asr["local"]
        self._select_combo(self._local_model, local["model"])
        self._select_combo(self._device, local["device"])
        self._select_combo(self._compute, local["compute_type"])
        remote = asr["remote"]
        self._remote_url.setText(remote["base_url"])
        self._remote_key.setText(remote["api_key"])
        self._remote_model.setText(remote["model"])
        image = image_settings()["remote"]
        self._image_url.setText(image["base_url"])
        self._image_key.setText(image["api_key"])
        self._image_model.setText(image["model"])
        for box in (self._asr_provider, self._local_model, self._device, self._compute):
            self._combo_height(box)
        self._sync_asr_mode()
        self._probe()

    @staticmethod
    def _select_combo(box: QComboBox, value: str) -> None:
        idx = box.findData(value)
        if idx < 0:
            box.addItem(value, value)
            idx = box.findData(value)
        box.setCurrentIndex(max(idx, 0))

    def _sync_asr_mode(self) -> None:
        local = self._asr_provider.currentData() == "local"
        for box in (self._local_model, self._device, self._compute):
            box.setEnabled(local)
        self._btn_warm.setEnabled(local and not self._busy)
        for box in (self._remote_url, self._remote_key, self._remote_model):
            box.setEnabled(not local)

    def _collect(self) -> dict:
        catalog = load_catalog()
        catalog["asr"] = {
            "provider": str(self._asr_provider.currentData() or "local"),
            "local": {
                "model": str(self._local_model.currentData() or "base.en"),
                "device": str(self._device.currentData() or "cpu"),
                "compute_type": str(self._compute.currentData() or "int8"),
            },
            "remote": {
                "base_url": self._remote_url.text().strip(),
                "api_key": self._remote_key.text().strip(),
                "model": self._remote_model.text().strip() or "whisper-1",
            },
        }
        catalog["image"] = {
            "provider": "remote",
            "remote": {
                "base_url": self._image_url.text().strip(),
                "api_key": self._image_key.text().strip(),
                "model": self._image_model.text().strip(),
            },
        }
        return catalog

    def _save(self) -> None:
        save_catalog(self._collect())
        self._set_status("已保存。检测下面这一行是否变成可用。")
        self._probe()

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self._btn_probe.setEnabled(not busy)
        self._btn_save.setEnabled(not busy)
        self._sync_asr_mode()

    def _set_status(self, text: str) -> None:
        self._status.setText(text)
        self._set_busy(False)

    def _probe(self) -> None:
        self._save_quiet()
        self._set_busy(True)
        self._status.setText("正在检测…")

        def job() -> None:
            from app.common.asr import probe_status

            status = probe_status()
            mark = "可用" if status.get("ok") else "不可用"
            self._note.emit(f"{mark}。{status.get('detail', '')}")

        threading.Thread(target=job, daemon=True).start()

    def _save_quiet(self) -> None:
        save_catalog(self._collect())

    def _warm(self) -> None:
        if self._asr_provider.currentData() != "local":
            self._set_status("当前是远端 API，不需要在本机下载权重。")
            return
        self._save_quiet()
        self._set_busy(True)
        self._status.setText("正在下载并载入本地模型，首次可能要几分钟…")

        def job() -> None:
            try:
                from app.common.asr import warm_local

                message = warm_local()
            except Exception as exc:  # noqa: BLE001
                message = f"加载失败：{exc}"
            self._note.emit(message)

        threading.Thread(target=job, daemon=True).start()
