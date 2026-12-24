# -*- coding: utf-8 -*-
"""TED、美国之音、BBC 的听力订阅。原文进阅读器，逐句听和听写都走那一套。"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from PySide2.QtCore import Qt, QSize, QUrl
from PySide2.QtMultimedia import QMediaContent, QMediaPlayer
from PySide2.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from app.apps.english_learning import model as elm
from app.common.acquisition.contracts import FeedSourceSpec
from app.common.acquisition.rss_client import RssAcquisitionClient
from app.common.tts import Speaker
from app.common.typography import FONT_BODY, FONT_H2, FONT_H3, FONT_XS, label_css
from reading_engine.common.worker import Worker

from .reader_widget import SegmentedReader
from .sentence_cursor import dictation_matches


def _button_height() -> int:
    return int(FONT_BODY * 1.6 + 12)


class ListeningLibraryPage(QWidget):
    """订阅节目，打开一期后用阅读器逐句听，也可以听写。"""

    def __init__(
        self,
        workspace: Dict[str, Any],
        on_save: Optional[Callable[[], None]] = None,
        get_mode: Optional[Callable[[], str]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("ListeningLibrary")
        self._ws = workspace
        self._on_save = on_save
        self._get_mode = get_mode or (lambda: "read")
        self._workers: set = set()
        self._fetching = False
        self._auto_fetched = False
        self._current: Optional[Dict[str, Any]] = None
        self._dictating = False
        self._player = QMediaPlayer(self)
        self._player.mediaStatusChanged.connect(self._on_audio_status)
        Speaker.instance().state_changed.connect(self._on_speaker)
        self._build()
        self._reload_sources()
        self._reload_list()

    def _reading(self) -> Dict[str, Any]:
        return elm._ensure_reading(self._ws)

    def _sources(self) -> List[Dict[str, Any]]:
        rows = self._reading().get("listening_sources") or []
        return [row for row in rows if isinstance(row, dict)]

    def _items(self) -> List[Dict[str, Any]]:
        rows = self._reading().get("listening_items") or []
        return [row for row in rows if isinstance(row, dict)]

    def _build(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        root.addWidget(split)

        left = QWidget()
        left.setMinimumWidth(280)
        lay = QVBoxLayout(left)
        lay.setContentsMargins(0, 0, 8, 0)
        lay.setSpacing(8)
        title = QLabel("听力素材")
        title.setStyleSheet(label_css(FONT_H3, "#F8FAFC"))
        lay.addWidget(title)
        note = QLabel("订阅 TED、美国之音和 BBC 的公开节目。打不开就显示对方的错误，不会换成别的新闻。")
        note.setWordWrap(True)
        note.setStyleSheet(label_css(FONT_XS, "#94A3B8"))
        lay.addWidget(note)

        self._checks: Dict[str, QCheckBox] = {}
        self._check_host = QVBoxLayout()
        self._check_host.setSpacing(6)
        lay.addLayout(self._check_host)

        self._update = QPushButton("更新节目单")
        self._update.setProperty("primary", True)
        self._update.setMinimumHeight(_button_height())
        self._update.clicked.connect(self._fetch)
        lay.addWidget(self._update)

        self._status = QLabel("还没有节目。打开这一页时，如果列表是空的，会自动要一次。")
        self._status.setWordWrap(True)
        self._status.setStyleSheet(label_css(FONT_XS, "#94A3B8"))
        lay.addWidget(self._status)

        self._list = QListWidget()
        self._list.currentItemChanged.connect(self._on_pick)
        lay.addWidget(self._list, 1)
        split.addWidget(left)

        right = QWidget()
        right_lay = QVBoxLayout(right)
        right_lay.setContentsMargins(8, 0, 0, 0)
        right_lay.setSpacing(8)
        self._episode_title = QLabel("选一期节目")
        self._episode_title.setWordWrap(True)
        self._episode_title.setStyleSheet(label_css(FONT_H2, "#F8FAFC"))
        right_lay.addWidget(self._episode_title)
        self._episode_meta = QLabel("原声是整段录音。逐句朗读用语音合成读当前这一句。没有原声时，整段播放不可用。")
        self._episode_meta.setWordWrap(True)
        self._episode_meta.setStyleSheet(label_css(FONT_XS, "#94A3B8"))
        right_lay.addWidget(self._episode_meta)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        self._audio = QPushButton("播放原声")
        self._pause = QPushButton("暂停原声")
        self._dictate = QPushButton("听写")
        self._dictate.setCheckable(True)
        for button in (self._audio, self._pause, self._dictate):
            button.setMinimumHeight(_button_height())
        self._audio.setProperty("primary", True)
        self._audio.clicked.connect(self._play_original)
        self._pause.clicked.connect(self._pause_original)
        self._dictate.toggled.connect(self._on_dictate)
        self._audio.setEnabled(False)
        actions.addWidget(self._audio, 1)
        actions.addWidget(self._pause, 1)
        actions.addWidget(self._dictate, 1)
        right_lay.addLayout(actions)

        self._dict_box = QFrame()
        self._dict_box.setObjectName("ListeningDictation")
        self._dict_box.setStyleSheet(
            "#ListeningDictation { background:#111c33; border:1px solid #334155; border-radius:12px; }"
        )
        dict_lay = QVBoxLayout(self._dict_box)
        dict_lay.setContentsMargins(12, 12, 12, 12)
        dict_lay.setSpacing(8)
        hint = QLabel("原文先藏起来。听完这一句再写下来，然后核对。")
        hint.setWordWrap(True)
        hint.setStyleSheet(label_css(FONT_XS, "#93C5FD"))
        dict_lay.addWidget(hint)
        self._dict_edit = QLineEdit()
        self._dict_edit.setPlaceholderText("在这里写下刚听到的句子")
        self._dict_edit.setMinimumHeight(_button_height())
        dict_lay.addWidget(self._dict_edit)
        self._check = QPushButton("核对")
        self._check.setProperty("primary", True)
        self._check.setMinimumHeight(_button_height())
        self._check.clicked.connect(self._check_dictation)
        dict_lay.addWidget(self._check)
        self._dict_result = QLabel("")
        self._dict_result.setWordWrap(True)
        self._dict_result.setStyleSheet(label_css(FONT_BODY, "#E2E8F0"))
        dict_lay.addWidget(self._dict_result)
        self._dict_box.setVisible(False)
        right_lay.addWidget(self._dict_box)

        self._reader = SegmentedReader(word_lookup=True)
        self._reader._deck_next.clicked.connect(self._clear_dictation_line)
        self._reader._deck_prev.clicked.connect(self._clear_dictation_line)
        right_lay.addWidget(self._reader, 1)
        split.addWidget(right)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)

    def refresh(self) -> None:
        self._reload_sources()
        self._reload_list()
        if not self._items() and not self._auto_fetched and not self._fetching:
            self._auto_fetched = True
            self._fetch()

    def set_mode(self, mode: str) -> None:
        self._reader.set_mode(mode)

    def _save(self) -> None:
        if callable(self._on_save):
            self._on_save()

    def _reload_sources(self) -> None:
        while self._check_host.count():
            item = self._check_host.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._checks.clear()
        for src in self._sources():
            box = QCheckBox(f"{src.get('publisher') or src.get('name')}  ·  {src.get('name')}")
            box.setChecked(bool(src.get("enabled", True)))
            box.toggled.connect(lambda on, sid=str(src.get("id")): self._toggle_source(sid, on))
            self._checks[str(src.get("id"))] = box
            self._check_host.addWidget(box)

    def _toggle_source(self, source_id: str, enabled: bool) -> None:
        for src in self._sources():
            if str(src.get("id")) == source_id:
                src["enabled"] = bool(enabled)
        self._save()
        self._reload_list()

    def _reload_list(self) -> None:
        enabled = {str(src.get("id")) for src in self._sources() if src.get("enabled", True)}
        current_id = ""
        if self._current:
            current_id = str(self._current.get("id") or "")
        self._list.blockSignals(True)
        self._list.clear()
        chosen: Optional[QListWidgetItem] = None
        row_h = int(FONT_BODY * 1.6 + 16)
        for row in self._items():
            if str(row.get("source_id") or "") not in enabled:
                continue
            label = f"{row.get('publisher') or row.get('source_name') or ''}   {row.get('title') or '未命名'}"
            item = QListWidgetItem(label.strip())
            item.setData(Qt.UserRole, str(row.get("id") or ""))
            item.setToolTip(str(row.get("title") or ""))
            item.setSizeHint(QSize(0, row_h))
            self._list.addItem(item)
            if current_id and str(row.get("id") or "") == current_id:
                chosen = item
        self._list.blockSignals(False)
        if chosen is not None:
            self._list.setCurrentItem(chosen)
        elif self._list.count() == 0:
            self._status.setText("订阅开着，但还没有缓存的节目。点「更新节目单」。")

    def _fetch(self) -> None:
        if self._fetching:
            return
        specs = [
            FeedSourceSpec(
                id=str(src.get("id") or ""),
                name=str(src.get("name") or ""),
                url=str(src.get("url") or ""),
                category="english_listening",
                language="en",
            )
            for src in self._sources()
            if src.get("enabled", True) and str(src.get("url") or "")
        ]
        if not specs:
            self._status.setText("先勾选至少一个节目。")
            return
        self._fetching = True
        self._update.setEnabled(False)
        self._status.setText("正在向这些节目的网站要列表…")
        worker = Worker(self._fetch_now, specs)
        worker.finished_ok.connect(self._on_fetched)
        worker.failed.connect(self._on_fetch_failed)
        worker.finished.connect(lambda _=None, w=worker: self._workers.discard(w))
        self._workers.add(worker)
        worker.start()

    @staticmethod
    def _fetch_now(specs: List[FeedSourceSpec]):
        client = RssAcquisitionClient(timeout=45.0)
        return client.refresh_sources(specs, max_items_per_source=20, timeout_sec=25)

    def _on_fetch_failed(self, message: str) -> None:
        self._fetching = False
        self._update.setEnabled(True)
        self._status.setText("更新失败：" + str(message or "未知错误"))

    def _on_fetched(self, results: Any) -> None:
        self._fetching = False
        self._update.setEnabled(True)
        if not isinstance(results, list):
            self._status.setText("更新没有返回节目单。")
            return
        by_source: Dict[str, List[Dict[str, Any]]] = {}
        errors: List[str] = []
        names = {str(src.get("id")): str(src.get("publisher") or src.get("name") or "") for src in self._sources()}
        for result in results:
            source = getattr(result, "source", None)
            source_id = str(getattr(source, "id", "") or "")
            error = str(getattr(result, "error", "") or "")
            items = list(getattr(result, "items", []) or [])
            if error and not items:
                errors.append(f"{names.get(source_id) or source_id}：{error}")
                continue
            packed = []
            for item in items:
                extras = getattr(item, "extras", {}) or {}
                packed.append(
                    {
                        "id": str(getattr(item, "id", "") or ""),
                        "title": str(getattr(item, "title", "") or ""),
                        "url": str(getattr(item, "url", "") or ""),
                        "body_text": str(getattr(item, "body_text", "") or ""),
                        "published_at": str(getattr(item, "published_at", "") or ""),
                        "source_id": source_id,
                        "source_name": str(getattr(item, "source_name", "") or getattr(source, "name", "") or ""),
                        "publisher": names.get(source_id) or str(getattr(source, "name", "") or ""),
                        "audio_url": str(extras.get("audio_url") or ""),
                    }
                )
            by_source[source_id] = packed
        kept = [row for row in self._items() if str(row.get("source_id") or "") not in by_source]
        fresh: List[Dict[str, Any]] = []
        for rows in by_source.values():
            fresh.extend(rows)
        self._reading()["listening_items"] = fresh + kept
        self._save()
        self._reload_list()
        if errors and not fresh:
            self._status.setText("网络到不了对方网站。" + " ".join(errors))
        elif errors:
            self._status.setText(f"拿到 {len(fresh)} 期。有的站点没打开：" + " ".join(errors))
        else:
            self._status.setText(f"拿到 {len(fresh)} 期。点一期，再用「下一句」逐句听。")

    def _on_pick(self, current: Optional[QListWidgetItem], _previous=None) -> None:
        if current is None:
            return
        item_id = str(current.data(Qt.UserRole) or "")
        row = next((item for item in self._items() if str(item.get("id") or "") == item_id), None)
        if row is None:
            return
        self._current = row
        self._pause_original()
        self._episode_title.setText(str(row.get("title") or "未命名"))
        audio = str(row.get("audio_url") or "")
        when = str(row.get("published_at") or "")
        who = str(row.get("publisher") or row.get("source_name") or "")
        if audio:
            self._episode_meta.setText(f"{who}  {when}  有整段原声。逐句按钮读的是合成语音，不是从原声里切出来的。")
        else:
            self._episode_meta.setText(f"{who}  {when}  这一期没有原声地址，只能逐句用语音合成来听。")
        self._audio.setEnabled(bool(audio))
        body = str(row.get("body_text") or "").strip()
        self._reader.set_segmented_text(body or "这一期没有原文。", title=str(row.get("title") or ""), source="listen")
        self._clear_dictation_line()

    def _play_original(self) -> None:
        audio = str((self._current or {}).get("audio_url") or "")
        if not audio:
            self._episode_meta.setText("这一期没有原声地址。")
            return
        self._reader.stop()
        self._player.setMedia(QMediaContent(QUrl(audio)))
        self._player.play()
        self._episode_meta.setText("正在播放整段原声。点「下一句」会暂停原声，改读这一句的合成语音。")

    def _pause_original(self) -> None:
        if self._player.state() != QMediaPlayer.StoppedState:
            self._player.pause()

    def _on_audio_status(self, status) -> None:
        if status != QMediaPlayer.InvalidMedia:
            return
        detail = self._player.errorString() or "地址打不开"
        self._episode_meta.setText("原声没有播出来：" + detail)

    def _on_speaker(self, state: str) -> None:
        if state == "playing" and self._player.state() == QMediaPlayer.PlayingState:
            self._player.pause()

    def _on_dictate(self, on: bool) -> None:
        self._dictating = bool(on)
        self._dict_box.setVisible(self._dictating)
        self._reader.set_transcript_hidden(self._dictating)
        self._dict_result.setText("点阅读器里的「下一句」，听完再写。" if self._dictating else "")
        if not self._dictating:
            self._clear_dictation_line()

    def _clear_dictation_line(self) -> None:
        self._dict_edit.clear()
        if self._dictating:
            self._dict_result.setText("听这一句，写下来，再点核对。")

    def _check_dictation(self) -> None:
        expected = self._reader.current_sentence_text()
        if not expected:
            self._dict_result.setText("还没有在听的句子。先点「下一句」。")
            return
        if dictation_matches(self._dict_edit.text(), expected):
            self._dict_result.setText("对了。可以点「下一句」。")
            return
        self._dict_result.setText("还不一致。标点和大小写不算，单词要一样。")
