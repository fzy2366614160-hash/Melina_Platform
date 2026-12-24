"""代码训练营首页：今日题目在左，教练、嘱托和题库在主区域。"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, List

from PySide2.QtCore import Qt, QTimer, Signal
from PySide2.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from app.apps.code_camp import theme as cc_theme
from app.apps.code_camp.api_client import CodeCampApiClient
from app.apps.code_camp.workers import ApiWorker
from app.common import shared_modules
from app.common.typography import FONT_BODY, FONT_PAGE, font, label_css
from app.common.workers import run_worker

_WEEK = "一二三四五六日"
_LEFT_W = 320


class HomePanel(QWidget):
    open_task = Signal(str, str)
    open_module = Signal(str, str)

    def __init__(self, client: CodeCampApiClient) -> None:
        super().__init__()
        self.setObjectName("CodeCampHome")
        self._client = client
        self._daily = shared_modules.load("code_camp_daily")
        self._workers: list = []
        self._busy = False
        self._chat_busy = False
        self._catalog_busy = False
        self._rest: List[str] = []
        self._online = None
        self._sized = False
        self._modules: List[Dict[str, Any]] = []
        self._chat_blob = ""
        self._plan: Dict[str, Any] = self._daily.default_state()
        self._build()
        self._reload_local()
        self._timer = QTimer(self)
        self._timer.setInterval(25000)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        QTimer.singleShot(800, self._tick)

    def agent_context(self) -> Dict[str, str]:
        today = self._plan.get("today") if isinstance(self._plan.get("today"), dict) else {}
        lines = [str(today.get("note") or "").strip()]
        for task in today.get("tasks") or []:
            if not isinstance(task, dict):
                continue
            pillar = "场景" if task.get("pillar") == "scenario" else "算法"
            lines.append(f"- {pillar} {task.get('title') or ''}（{task.get('status') or 'todo'}）")
        body = "今天的训练：\n" + ("\n".join(line for line in lines if line) or "还没有出题。")
        return {
            "title": "今日训练",
            "scope_folder_title": "首页",
            "chat_key": "cc:home:" + date.today().isoformat(),
            "plain_text": body,
            "track": "home",
            "app_zone": "code_camp",
        }

    def showEvent(self, event) -> None:
        super().showEvent(event)
        QTimer.singleShot(0, self._apply_split)
        if not self._modules:
            QTimer.singleShot(0, self._load_catalog)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_split()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(10)
        root.addWidget(self._header())
        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        split.setHandleWidth(8)
        left = self._task_column()
        main = self._main_column()
        left.setMinimumWidth(280)
        main.setMinimumWidth(360)
        split.addWidget(left)
        split.addWidget(main)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        self._split = split
        root.addWidget(split, 1)

    def _apply_split(self) -> None:
        width = self._split.width()
        if width < 640:
            return
        if self._sized:
            return
        self._sized = True
        left = min(_LEFT_W, width - 360)
        self._split.setSizes([left, width - left])

    def _header(self) -> QWidget:
        wrap = QWidget()
        lay = QHBoxLayout(wrap)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        text = QVBoxLayout()
        text.setSpacing(4)
        title = QLabel("今天的训练")
        title.setStyleSheet(label_css(FONT_PAGE, cc_theme.TEXT, weight=700))
        self._date = QLabel("")
        self._date.setWordWrap(True)
        self._date.setStyleSheet(cc_theme.body_css())
        self._backend = QLabel("还没检查后端")
        self._backend.setWordWrap(True)
        self._backend.setStyleSheet(cc_theme.muted_css())
        self._notice = QLabel("")
        self._notice.setWordWrap(True)
        self._notice.setStyleSheet(cc_theme.muted_css())
        text.addWidget(title)
        text.addWidget(self._date)
        text.addWidget(self._backend)
        text.addWidget(self._notice)
        lay.addLayout(text, 1)
        lay.addWidget(self._action("学习设定", self._open_settings), 0, Qt.AlignTop)
        return wrap

    def _task_column(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 8, 0)
        lay.setSpacing(8)
        caption = QLabel("今日题目")
        caption.setStyleSheet(cc_theme.doc_title_css())
        lay.addWidget(caption)
        actions = QHBoxLayout()
        actions.setSpacing(8)
        actions.addWidget(self._action("现在出题", lambda: self._manual("pick")), 1)
        actions.addWidget(self._action("现在批改", lambda: self._manual("grade")), 1)
        lay.addLayout(actions)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        host = QWidget()
        self._tasks = QVBoxLayout(host)
        self._tasks.setContentsMargins(0, 0, 0, 0)
        self._tasks.setSpacing(8)
        scroll.setWidget(host)
        lay.addWidget(scroll, 1)
        return page

    def _main_column(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(8, 0, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(self._note_card())
        lay.addWidget(self._catalog_card())
        lay.addWidget(self._coach_card(), 1)
        return page

    def _note_card(self) -> QWidget:
        frame = QFrame()
        frame.setObjectName("CoachNote")
        frame.setStyleSheet(
            f"QFrame#CoachNote {{ background:{cc_theme.BG_CARD}; border:none; border-radius:8px; }}"
        )
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(6)
        caption = QLabel("教练嘱托")
        caption.setStyleSheet(cc_theme.doc_title_css())
        self._note = QLabel("出题之后，教练会写今天先做什么。")
        self._note.setWordWrap(True)
        self._note.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self._note.setMinimumHeight(int(FONT_BODY * 1.6 * 2) + 8)
        self._note.setStyleSheet(cc_theme.body_css())
        lay.addWidget(caption)
        lay.addWidget(self._note)
        return frame

    def _catalog_card(self) -> QWidget:
        frame = QFrame()
        frame.setObjectName("BankCatalog")
        frame.setStyleSheet("QFrame#BankCatalog { background: transparent; border: none; }")
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        caption = QLabel("题库")
        caption.setStyleSheet(cc_theme.doc_title_css())
        self._catalog_hint = QLabel("正在读取题库目录。")
        self._catalog_hint.setWordWrap(True)
        self._catalog_hint.setStyleSheet(cc_theme.muted_css())
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setMaximumHeight(240)
        scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        host = QWidget()
        self._catalog = QVBoxLayout(host)
        self._catalog.setContentsMargins(0, 0, 0, 0)
        self._catalog.setSpacing(4)
        scroll.setWidget(host)
        lay.addWidget(caption)
        lay.addWidget(self._catalog_hint)
        lay.addWidget(scroll)
        return frame

    def _coach_card(self) -> QWidget:
        frame = QWidget()
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        caption = QLabel("教练")
        caption.setStyleSheet(cc_theme.doc_title_css())
        self._chat = QPlainTextEdit()
        self._chat.setReadOnly(True)
        self._chat.setFont(font(FONT_BODY))
        self._chat.setStyleSheet(cc_theme.text_edit_qss())
        self._chat.setPlaceholderText("可以问今天先做哪一道，或者卡在哪一类判断。")
        self._chat.setMinimumHeight(int(FONT_BODY * 1.6 * 4) + 12)
        row = QHBoxLayout()
        row.setSpacing(8)
        self._ask = QLineEdit()
        self._ask.setPlaceholderText("问教练一句")
        self._ask.setMinimumHeight(int(FONT_BODY * 1.6) + 12)
        self._ask.setStyleSheet(cc_theme.ask_input_qss())
        self._ask.returnPressed.connect(self._send)
        row.addWidget(self._ask, 1)
        row.addWidget(self._action("发送", self._send, primary=True))
        lay.addWidget(caption)
        lay.addWidget(self._chat, 1)
        lay.addLayout(row)
        return frame

    def _action(self, text: str, slot, primary: bool = False) -> QPushButton:
        btn = QPushButton(text)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setMinimumHeight(int(FONT_BODY * 1.6) + 12)
        btn.setStyleSheet(cc_theme.btn_primary_qss() if primary else cc_theme.btn_qss())
        btn.clicked.connect(slot)
        return btn

    def _open_settings(self) -> None:
        plan = self._load()
        schedule = plan["schedule"]
        dialog = QDialog(self)
        dialog.setWindowTitle("学习设定")
        dialog.setObjectName("CodeCampSchedule")
        dialog.setMinimumWidth(560)
        dialog.setStyleSheet(
            f"QDialog#CodeCampSchedule {{ background:{cc_theme.BG_WINDOW}; color:{cc_theme.TEXT}; }}"
        )
        lay = QVBoxLayout(dialog)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(8)
        enabled = QCheckBox("到点自动出题和批改")
        enabled.setChecked(bool(schedule.get("enabled")))
        enabled.setStyleSheet(label_css(FONT_BODY, cc_theme.TEXT))
        pick = self._dialog_field(lay, "出题时间", str(schedule.get("pick_time") or "09:00"))
        grade = self._dialog_field(lay, "批改时间", str(schedule.get("grade_time") or "21:30"))
        algo = self._dialog_field(lay, "算法题数量", str(schedule.get("algorithm_count") or 0))
        scene = self._dialog_field(lay, "场景题数量", str(schedule.get("scenario_count") or 0))
        lay.insertWidget(0, enabled)
        days = QHBoxLayout()
        days.setSpacing(6)
        chosen = set(schedule.get("weekdays") or [])
        buttons: List[QPushButton] = []
        for index, name in enumerate(_WEEK, start=1):
            btn = QPushButton(name)
            btn.setCheckable(True)
            btn.setChecked(index in chosen)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setMinimumHeight(int(FONT_BODY * 1.6) + 12)
            btn.setStyleSheet(cc_theme.nav_btn_qss(btn.isChecked()))
            btn.clicked.connect(lambda _=False, b=btn: b.setStyleSheet(cc_theme.nav_btn_qss(b.isChecked())))
            days.addWidget(btn, 1)
            buttons.append(btn)
        lay.addLayout(days)
        actions = QHBoxLayout()
        actions.setSpacing(8)
        cancel = self._action("关闭", dialog.reject)
        save = self._action("保存设定", dialog.accept, primary=True)
        actions.addWidget(cancel, 1)
        actions.addWidget(save, 1)
        lay.addLayout(actions)
        if dialog.exec_() != QDialog.Accepted:
            return
        plan["schedule"] = {
            "enabled": enabled.isChecked(),
            "pick_time": pick.text().strip(),
            "grade_time": grade.text().strip(),
            "algorithm_count": algo.text().strip(),
            "scenario_count": scene.text().strip(),
            "weekdays": [i for i, btn in enumerate(buttons, start=1) if btn.isChecked()],
        }
        plan = self._daily.normalize(plan)
        self._save(plan)
        self._paint(plan)
        if not plan["schedule"]["weekdays"]:
            self._notice.setText("没有选学习日，定时不会出题。")
        else:
            self._notice.setText("设定已保存。")

    def _dialog_field(self, lay: QVBoxLayout, caption: str, value: str) -> QLineEdit:
        label = QLabel(caption)
        label.setStyleSheet(cc_theme.muted_css())
        edit = QLineEdit(value)
        edit.setMinimumHeight(int(FONT_BODY * 1.6) + 12)
        edit.setStyleSheet(cc_theme.ask_input_qss())
        lay.addWidget(label)
        lay.addWidget(edit)
        return edit

    def _reload_local(self) -> None:
        try:
            self._plan = self._load()
        except Exception as exc:
            self._notice.setText(str(exc))
            return
        self._paint(self._plan)

    def _load(self) -> Dict[str, Any]:
        data = self._client._ensure_local().load()
        return self._daily.normalize(data.get("daily"))

    def _save(self, plan: Dict[str, Any]) -> None:
        store = self._client._ensure_local()
        data = store.load()
        data["daily"] = self._daily.normalize(plan)
        store.save(data)
        self._plan = data["daily"]

    def _paint(self, plan: Dict[str, Any]) -> None:
        self._plan = plan
        schedule = plan["schedule"]
        today = plan["today"]
        self._date.setText(
            f"{date.today().isoformat()}  ·  {schedule['pick_time']} 出 "
            f"{schedule['algorithm_count']} 道算法、{schedule['scenario_count']} 道场景，"
            f"{schedule['grade_time']} 批改"
        )
        waiting = any(str(item.get("status") or "") == "waiting_backend" for item in plan.get("queue") or [])
        if self._online is False or waiting:
            self._backend.setText("后端不在线，到点的出题和批改会等它起来再做")
        elif self._online is True:
            self._backend.setText("后端在线")
        note = str(today.get("note") or "").strip()
        same_day = today.get("date") == date.today().isoformat() and today.get("picked")
        if note:
            self._note.setText(note)
        elif same_day:
            self._note.setText("题目已经选出，教练嘱托还在写。")
        else:
            self._note.setText("出题之后，教练会写今天先做什么。")
        self._paint_tasks(today)
        self._paint_chat(plan)

    def _paint_tasks(self, today: Dict[str, Any]) -> None:
        while self._tasks.count():
            item = self._tasks.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        tasks = [t for t in today.get("tasks") or [] if isinstance(t, dict)]
        same_day = today.get("date") == date.today().isoformat() and today.get("picked")
        if not same_day or not tasks:
            empty = QLabel("到点会从题库抽算法题和场景题。也可以现在出题。")
            empty.setWordWrap(True)
            empty.setStyleSheet(cc_theme.body_css())
            self._tasks.addWidget(empty)
        else:
            for task in tasks:
                self._tasks.addWidget(self._card(task))
        self._tasks.addStretch(1)

    def _card(self, task: Dict[str, Any]) -> QWidget:
        frame = QFrame()
        frame.setObjectName("DailyTask")
        frame.setStyleSheet(
            f"QFrame#DailyTask {{ background:{cc_theme.BG_CARD}; border:none; border-radius:8px; }}"
        )
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(8)
        pillar = "场景" if task.get("pillar") == "scenario" else "算法"
        text = QLabel(f"{pillar}\n{task.get('title') or task.get('path') or ''}\n{_status_text(task)}")
        text.setWordWrap(True)
        text.setStyleSheet(cc_theme.body_css())
        go = QPushButton("去做")
        go.setCursor(Qt.PointingHandCursor)
        go.setMinimumHeight(int(FONT_BODY * 1.6) + 12)
        go.setStyleSheet(cc_theme.btn_qss())
        path = str(task.get("path") or "")
        kind = str(task.get("pillar") or "algorithm")
        go.clicked.connect(lambda _=False, p=path, k=kind: self.open_task.emit(k, p))
        lay.addWidget(text)
        lay.addWidget(go)
        return frame

    def _paint_chat(self, plan: Dict[str, Any]) -> None:
        lines = []
        for item in plan.get("messages") or []:
            if not isinstance(item, dict):
                continue
            who = "教练" if item.get("role") == "coach" else "我"
            lines.append(f"{who}\n{item.get('text') or ''}")
        blob = "\n\n".join(lines)
        if blob != self._chat_blob:
            self._chat_blob = blob
            self._chat.setPlainText(blob)

    def _load_catalog(self) -> None:
        if self._catalog_busy or self._modules:
            return
        self._catalog_busy = True
        self._launch(self._client.practice_modules, self._on_modules, self._on_modules_fail)

    def _on_modules(self, res: object) -> None:
        self._catalog_busy = False
        data = res if isinstance(res, dict) else {}
        self._modules = [m for m in (data.get("modules") or []) if isinstance(m, dict)]
        self._online = True
        self._fill_catalog()
        self._backend.setText("后端在线")

    def _on_modules_fail(self, message: str) -> None:
        self._catalog_busy = False
        self._catalog_hint.setText("题库还没连上。后端起来后会再读目录。")
        self._notice.setText(message)

    def _fill_catalog(self) -> None:
        while self._catalog.count():
            item = self._catalog.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        groups = (
            ("算法", "algorithm"),
            ("场景", "scenario"),
        )
        shown = 0
        for title, kind in groups:
            rows = [m for m in self._modules if str(m.get("kind") or "") == kind]
            if not rows:
                continue
            heading = QLabel(title)
            heading.setStyleSheet(cc_theme.muted_css())
            self._catalog.addWidget(heading)
            for module in rows:
                shown += 1
                self._catalog.addWidget(self._module_link(module, kind))
        self._catalog.addStretch(1)
        if shown:
            self._catalog_hint.setText(f"{shown} 个模块，点一下进入题目列表。")
        else:
            self._catalog_hint.setText("题库里还没有模块。")

    def _module_link(self, module: Dict[str, Any], kind: str) -> QPushButton:
        module_id = str(module.get("id") or "")
        title = str(module.get("title") or module_id)
        todo = int(module.get("todo") or 0)
        total = int(module.get("total") or 0)
        btn = QPushButton(f"{title}    未做 {todo} / {total}")
        btn.setCursor(Qt.PointingHandCursor)
        btn.setMinimumHeight(int(FONT_BODY * 1.6) + 12)
        btn.setStyleSheet(cc_theme.nav_btn_qss(False, full_width=True))
        btn.clicked.connect(lambda _=False, k=kind, mid=module_id: self.open_module.emit(k, mid))
        return btn

    def _send(self) -> None:
        if self._chat_busy:
            return
        text = self._ask.text().strip()
        if not text:
            self._notice.setText("先写一句想问的。")
            return
        self._ask.clear()
        plan = self._daily.append_message(self._load(), "user", text)
        self._save(plan)
        self._paint(plan)
        self._chat_busy = True
        self._ask.setReadOnly(True)
        tasks = list(plan["today"]["tasks"])
        history = list(plan["messages"][:-1])
        self._launch(
            lambda: self._client.home_coach(text, tasks, history),
            self._on_chat,
            self._on_chat_fail,
        )

    def _on_chat(self, res: object) -> None:
        data = res if isinstance(res, dict) else {}
        answer = str(data.get("answer") or "").strip() or "教练没有返回内容。"
        plan = self._daily.append_message(self._load(), "coach", answer)
        self._save(plan)
        self._chat_busy = False
        self._ask.setReadOnly(False)
        self._online = True
        self._paint(plan)

    def _on_chat_fail(self, message: str) -> None:
        plan = self._daily.append_message(self._load(), "coach", message)
        self._save(plan)
        self._chat_busy = False
        self._ask.setReadOnly(False)
        self._paint(plan)

    def _tick(self) -> None:
        if self._busy:
            return
        try:
            plan = self._load()
        except Exception as exc:
            self._notice.setText(str(exc))
            return
        self._paint(plan)
        actions = self._daily.pending_actions(plan, datetime.now())
        if not actions:
            return
        self._rest = actions
        self._busy = True
        self._probe()

    def _manual(self, action: str) -> None:
        if self._busy:
            return
        plan = self._load()
        today = plan["today"]
        if action == "grade" and not (today.get("date") == date.today().isoformat() and today.get("picked")):
            self._notice.setText("先出今天的题，再批改。")
            return
        self._rest = [action]
        self._busy = True
        self._probe()

    def _probe(self) -> None:
        self._launch(self._client.backend_online, self._after_probe)

    def _after_probe(self, online: object) -> None:
        self._online = bool(online)
        if not self._online:
            plan = self._daily.mark_waiting(self._load(), list(self._rest), datetime.now())
            self._save(plan)
            self._busy = False
            self._rest = []
            self._paint(plan)
            return
        self._dispatch()

    def _dispatch(self) -> None:
        if not self._rest:
            self._busy = False
            self._paint(self._plan)
            return
        action = self._rest[0]
        plan = self._load()
        if action == "pick":
            schedule = plan["schedule"]
            algo = int(schedule["algorithm_count"])
            scene = int(schedule["scenario_count"])
            self._launch(lambda: self._client.daily_pick(algo, scene, []), self._picked)
            return
        paths = [str(t.get("path") or "") for t in plan["today"]["tasks"] if t.get("path")]
        if not paths:
            self._graded({"results": []})
            return
        self._launch(lambda: self._client.daily_grade(paths), self._graded)

    def _picked(self, res: object) -> None:
        data = res if isinstance(res, dict) else {}
        plan = self._daily.apply_pick(self._load(), date.today().isoformat(), data)
        self._save(plan)
        self._paint(plan)
        tasks = list(plan["today"]["tasks"])
        if not tasks:
            self._rest = self._rest[1:]
            self._notice.setText("题库里没有未完成的算法题或场景题。")
            self._dispatch()
            return
        self._note.setText("教练正在写今天的嘱托。")
        self._launch(lambda: self._client.daily_note(tasks), self._noted, self._note_failed)

    def _note_failed(self, _message: str) -> None:
        self._noted({"note": ""})

    def _noted(self, res: object) -> None:
        data = res if isinstance(res, dict) else {}
        note = str(data.get("note") or "").strip() or _local_note(self._plan["today"]["tasks"])
        plan = self._daily.set_note(self._load(), note)
        self._save(plan)
        self._rest = self._rest[1:]
        self._paint(plan)
        self._notice.setText("今天的题已经选出。")
        self._dispatch()

    def _graded(self, res: object) -> None:
        data = res if isinstance(res, dict) else {}
        results = data.get("results") if isinstance(data.get("results"), list) else []
        plan = self._daily.apply_grades(self._load(), results)
        self._save(plan)
        self._rest = self._rest[1:]
        self._paint(plan)
        self._notice.setText("今天的题已经批改。")
        self._dispatch()

    def _launch(self, fn, ok, on_error=None) -> None:
        worker = ApiWorker(fn)
        worker.finished.connect(lambda res, done=ok: done(res))
        worker.error.connect(on_error or self._fail)
        run_worker(self._workers, worker)

    def _fail(self, message: str) -> None:
        self._busy = False
        self._rest = []
        self._notice.setText(message)


def _status_text(task: Dict[str, Any]) -> str:
    status = str(task.get("status") or "todo")
    passed = int(task.get("passed") or 0)
    total = int(task.get("total") or 0)
    if status == "passed":
        return f"通过 {passed}/{total}"
    if status == "graded":
        return f"已批改 {passed}/{total}"
    return "还没做"


def _local_note(tasks: List[Dict[str, Any]]) -> str:
    bits = []
    for task in tasks:
        pillar = "场景" if task.get("pillar") == "scenario" else "算法"
        bits.append(f"{pillar}《{task.get('title') or task.get('path') or ''}》")
    if not bits:
        return "今天还没有抽出题目。"
    return "今天先做" + "、".join(bits) + "。先把题面里的输入输出对上，再写函数。"
