"""右侧栏今日任务：贴清单、点完成、随手记。未完成的第二天还在。"""

from __future__ import annotations

from typing import Any, Dict, Optional

from PySide2.QtCore import Qt, Signal
from PySide2.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.apps.tasks.day_board_bridge import day_board
from app.common.storage import JsonStorage
from app.common.task_backend_client import TaskBackendClient
from app.common.tasks_store import load_tasks_data, save_tasks_data
from app.common.typography import FONT_BODY, FONT_EMPH, FONT_XS, button_css, font, input_css, label_css

_CAT = {"work": "工作", "growth": "进步", "routine": "规律", "misc": "杂事"}


class TodayBoardPanel(QWidget):
    changed = Signal()

    def __init__(
        self,
        storage: JsonStorage,
        parent: Optional[QWidget] = None,
        *,
        task_backend: Optional[TaskBackendClient] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("TodayBoardRoot")
        self.setStyleSheet("#TodayBoardRoot { background: transparent; }")
        self._storage = storage
        self._backend = task_backend
        self._data: Dict[str, Any] = {}
        self._open_key = ""
        self._workers: list = []
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)
        title = QLabel("今日任务")
        title.setFont(font(FONT_EMPH))
        title.setStyleSheet(label_css(FONT_EMPH, "#E2E8F0", weight=700))
        root.addWidget(title)
        hint = QLabel("一行一件事。工作写成 (工)，或在句尾写「工作」。拿不准归哪条时会先问。大任务仍在工作系统里维护。")
        hint.setWordWrap(True)
        hint.setFont(font(FONT_XS))
        hint.setStyleSheet(label_css(FONT_XS, "#94A3B8"))
        root.addWidget(hint)
        self._paste = QPlainTextEdit()
        self._paste.setPlaceholderText("回客户邮件 (工)\n晚上跑步")
        self._paste.setFont(font(FONT_BODY))
        self._paste.setMinimumHeight(96)
        self._paste.setStyleSheet(input_css(FONT_BODY, "#E2E8F0", "#0F172A", "#334155"))
        root.addWidget(self._paste, 0)
        write = QPushButton("写入今日")
        write.setFont(font(FONT_BODY))
        write.setMinimumHeight(40)
        write.setStyleSheet(button_css(FONT_BODY, "#FFFFFF", bg="#2563EB", border="none"))
        write.clicked.connect(self._on_ingest)
        root.addWidget(write, 0)
        self._summary = QLabel("")
        self._summary.setWordWrap(True)
        self._summary.setFont(font(FONT_XS))
        self._summary.setStyleSheet(label_css(FONT_XS, "#93C5FD"))
        root.addWidget(self._summary)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self._list_host = QWidget()
        self._list_layout = QVBoxLayout(self._list_host)
        self._list_layout.setContentsMargins(0, 0, 0, 0)
        self._list_layout.setSpacing(8)
        self._list_layout.addStretch(1)
        scroll.setWidget(self._list_host)
        root.addWidget(scroll, 1)
        note_title = QLabel("今天做了什么")
        note_title.setFont(font(FONT_BODY))
        note_title.setStyleSheet(label_css(FONT_BODY, "#E2E8F0", weight=600))
        root.addWidget(note_title)
        note_row = QHBoxLayout()
        self._note = QPlainTextEdit()
        self._note.setPlaceholderText("做了什么。能确定是哪一条就记上，不确定会先问你。")
        self._note.setFont(font(FONT_BODY))
        self._note.setMinimumHeight(72)
        self._note.setStyleSheet(input_css(FONT_BODY, "#E2E8F0", "#0F172A", "#334155"))
        note_row.addWidget(self._note, 1)
        save_note = QPushButton("记下")
        save_note.setFont(font(FONT_BODY))
        save_note.setMinimumHeight(44)
        save_note.setStyleSheet(button_css(FONT_BODY, "#FFFFFF", bg="#1D4ED8", border="none"))
        save_note.clicked.connect(self._on_log)
        note_row.addWidget(save_note, 0)
        root.addLayout(note_row)
        self._notes = QLabel("")
        self._notes.setWordWrap(True)
        self._notes.setFont(font(FONT_XS))
        self._notes.setStyleSheet(label_css(FONT_XS, "#CBD5E1"))
        root.addWidget(self._notes)

    def reload(self) -> None:
        data, _src = load_tasks_data(self._storage, self._backend)
        self._data = data if isinstance(data, dict) else {}
        self._render()

    def _persist(self) -> None:
        save_tasks_data(self._storage, self._data, self._backend)
        self.changed.emit()

    def _render(self) -> None:
        board = day_board().list_today(self._data)
        while self._list_layout.count() > 1:
            item = self._list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        rows = board.get("rows") or []
        for question in self._data.get("inbox_questions") or []:
            if isinstance(question, dict):
                self._list_layout.insertWidget(self._list_layout.count() - 1, self._question_widget(question))
        if not rows and not (self._data.get("inbox_questions") or []):
            empty = QLabel("今天还没有钉在板上的任务。")
            empty.setFont(font(FONT_BODY))
            empty.setStyleSheet(label_css(FONT_BODY, "#94A3B8"))
            self._list_layout.insertWidget(0, empty)
        else:
            for row in rows:
                self._list_layout.insertWidget(self._list_layout.count() - 1, self._row_widget(row))
        lines = []
        for note in board.get("notes") or []:
            flag = "工作" if note.get("work") else "其他"
            state = "已完成" if note.get("completed") else "进行中"
            lines.append(f"[{flag}/{state}] {note.get('text') or ''}")
        self._notes.setText("\n".join(lines) if lines else "今天还没有随手记录。")

    def _row_widget(self, row: Dict[str, Any]) -> QWidget:
        host = QFrame()
        key = str(row.get("task_id") or "")
        host.setObjectName("todayTaskRow")
        host.setStyleSheet("#todayTaskRow { background:#111827; border-radius:10px; }")
        lay = QVBoxLayout(host)
        lay.setContentsMargins(10, 8, 10, 8)
        lay.setSpacing(6)
        head = QHBoxLayout()
        cat = _CAT.get(str(row.get("todo_category") or ""), "任务")
        marks = [cat]
        if row.get("carried"):
            marks.append("延续")
        if row.get("done"):
            marks.append("已完成")
        title = QLabel(f"{'  '.join(marks)}  {row.get('title') or ''}")
        title.setWordWrap(True)
        title.setFont(font(FONT_BODY))
        title.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        title.setStyleSheet(label_css(FONT_BODY, "#E2E8F0", weight=600))
        head.addWidget(title, 1)
        lay.addLayout(head)
        progress = QLabel(f"进度 {int(row.get('progress') or 0)}%")
        progress.setFont(font(FONT_XS))
        progress.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        progress.setStyleSheet(label_css(FONT_XS, "#94A3B8"))
        lay.addWidget(progress)
        for sub in row.get("subtasks") or []:
            sub_host = QWidget()
            sub_lay = QHBoxLayout(sub_host)
            sub_lay.setContentsMargins(8, 0, 0, 0)
            label = QLabel(("已完成  " if sub.get("done") else "未完成  ") + str(sub.get("title") or ""))
            label.setWordWrap(True)
            label.setFont(font(FONT_XS))
            label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            label.setStyleSheet(label_css(FONT_XS, "#CBD5E1"))
            sub_lay.addWidget(label, 1)
            if not sub.get("done"):
                btn = QPushButton("完成")
                btn.setFont(font(FONT_XS))
                btn.setMinimumHeight(36)
                btn.setStyleSheet(button_css(FONT_XS, "#FFFFFF", bg="#166534", border="none"))
                sid = str(sub.get("id") or "")
                btn.clicked.connect(lambda _=False, t=key, s=sid: self._complete(t, s))
                sub_lay.addWidget(btn, 0)
            lay.addWidget(sub_host)
        if key == self._open_key:
            body = str(row.get("content") or "").strip()
            if body:
                detail = QLabel(body[:400])
                detail.setWordWrap(True)
                detail.setFont(font(FONT_XS))
                detail.setStyleSheet(label_css(FONT_XS, "#CBD5E1"))
                lay.addWidget(detail)
            if not row.get("done"):
                done = QPushButton("完成这条")
                done.setFont(font(FONT_BODY))
                done.setMinimumHeight(40)
                done.setStyleSheet(button_css(FONT_BODY, "#FFFFFF", bg="#166534", border="none"))
                done.clicked.connect(lambda _=False, t=key: self._complete(t, ""))
                lay.addWidget(done)
        host.mousePressEvent = lambda event, t=key: self._toggle(t)  # type: ignore[method-assign]
        host.setCursor(Qt.PointingHandCursor)
        return host

    def _toggle(self, task_id: str) -> None:
        self._open_key = "" if self._open_key == task_id else task_id
        self._render()

    def _complete(self, task_id: str, subtask_id: str) -> None:
        result = day_board().complete_by_id(self._data, task_id, subtask_id=subtask_id)
        if not result.get("ok"):
            self._summary.setText(str(result.get("error") or "没完成"))
            return
        self._persist()
        self._summary.setText(f"已完成：{result.get('title') or ''}")
        self._render()

    def _on_ingest(self) -> None:
        text = self._paste.toPlainText().strip()
        if not text:
            self._summary.setText("先贴上今天的清单。")
            return
        result = day_board().capture_inbox(self._data, text)
        if not result.get("count"):
            self._summary.setText("先写一件事。工作用 (工) 或句尾的「工作」。")
            return
        self._paste.clear()
        self._persist()
        self._summary.setText("已添加。正在看它属于哪一条，拿不准会问你。")
        self._render()
        self._start_maintain()

    def _question_widget(self, question: Dict[str, Any]) -> QWidget:
        card = QFrame()
        card.setObjectName("todayAskCard")
        card.setStyleSheet("#todayAskCard { background:#1E293B; border:1px solid #334155; border-radius:10px; }")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(8)
        title = QLabel(str(question.get("question") or "这条归到哪一条？"))
        title.setWordWrap(True)
        title.setFont(font(FONT_BODY))
        title.setStyleSheet(label_css(FONT_BODY, "#E2E8F0", weight=600))
        lay.addWidget(title)
        qid = str(question.get("id") or "")
        for option in question.get("options") or []:
            if not isinstance(option, dict):
                continue
            btn = QPushButton("归到「" + str(option.get("title") or "未命名") + "」")
            btn.setFont(font(FONT_BODY))
            btn.setMinimumHeight(40)
            btn.setStyleSheet(button_css(FONT_BODY, "#E2E8F0", bg="#111827", border="1px solid #334155"))
            picked = str(option.get("task_id") or "")
            btn.clicked.connect(lambda _=False, i=qid, c=picked: self._answer(i, c))
            lay.addWidget(btn)
        dismiss = QPushButton("单独放着" if question.get("kind") != "note" else "先不记")
        dismiss.setFont(font(FONT_XS))
        dismiss.setMinimumHeight(36)
        dismiss.setStyleSheet(button_css(FONT_XS, "#94A3B8", bg="transparent", border="none"))
        dismiss.clicked.connect(lambda _=False, i=qid: self._answer(i, ""))
        lay.addWidget(dismiss)
        return card

    def _answer(self, question_id: str, choice: str) -> None:
        result = day_board().answer_question(self._data, question_id, choice)
        if not result.get("ok"):
            self._summary.setText(str(result.get("error") or "没能处理"))
            return
        self._persist()
        if result.get("parent_title"):
            self._summary.setText(f"已归到「{result.get('parent_title')}」。")
        elif result.get("title"):
            self._summary.setText(f"已记在「{result.get('title')}」。")
        else:
            self._summary.setText("先单独放着。")
        self._render()

    def _start_maintain(self) -> None:
        from app.apps.tasks.task_filing import MaintainThread
        from app.common.workers import run_worker

        worker = MaintainThread(self._storage, self._backend)
        worker.done.connect(self._on_maintained)
        worker.failed.connect(self._summary.setText)
        run_worker(self._workers, worker)

    def _on_maintained(self, _result: object) -> None:
        self.reload()
        questions = [q for q in (self._data.get("inbox_questions") or []) if isinstance(q, dict)]
        if questions:
            self._summary.setText(str(questions[0].get("question") or "有一条还要你定一下。"))
        else:
            self._summary.setText("已记下。")

    def _on_log(self) -> None:
        text = self._note.toPlainText().strip()
        if not text:
            self._summary.setText("写一句今天做了什么。")
            return
        result = day_board().stage_note(self._data, text)
        if not result.get("ok"):
            self._summary.setText(str(result.get("error") or "没记下"))
            return
        self._note.clear()
        self._persist()
        self._summary.setText("正在对这句进度。拿不准会先问你。")
        self._start_maintain()
