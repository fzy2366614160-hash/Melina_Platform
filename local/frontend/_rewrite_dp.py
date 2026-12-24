# -*- coding: utf-8 -*-
import io, os

DP = r"e:\Python\pythonProjectAI\LLM\pyside\app\apps\english_learning\widgets\daily_plan_view.py"
RH = r"e:\Python\pythonProjectAI\LLM\pyside\app\apps\english_learning\widgets\reading_home.py"

def replace_region(s, start, end, new):
    i = s.index(start)
    j = s.index(end, i)
    return s[:i] + new + s[j:]

s = open(DP, encoding="utf-8").read()

NEW_HEADER = '''        self._btn_settings = QPushButton("生成今日计划")
        self._btn_settings.setMinimumHeight(40)
        self._btn_settings.setCursor(Qt.PointingHandCursor)
        self._btn_settings.setStyleSheet(el_theme.btn_primary_qss())
        self._btn_settings.clicked.connect(lambda: self._stack.setCurrentWidget(self._settings_page))
        head.addWidget(self._btn_settings, 0)
        ml.addLayout(head, 0)
'''

NEW_SETTINGS = '''    def _build_settings_page(self) -> None:
        from app.apps.english_learning.model import learning_wordbook_ids
        page = self._settings_page
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        # 头部：返回 + 标题
        head = QHBoxLayout()
        head.setSpacing(12)
        back = QPushButton("\u2190 \u8fd4\u56de")
        back.setMinimumHeight(40)
        back.setCursor(Qt.PointingHandCursor)
        back.setStyleSheet(el_theme.btn_ghost_qss())
        back.clicked.connect(lambda: self._stack.setCurrentWidget(self._main_page))
        head.addWidget(back, 0)
        t = QLabel("\u751f\u6210\u4eca\u65e5\u8ba1\u5212")
        t.setStyleSheet("font-size:22px; font-weight:800; color:#e2e8f0;")
        head.addWidget(t, 0)
        head.addStretch(1)
        lay.addLayout(head, 0)

        cap = QLabel("\u914d\u7f6e\u4eca\u5929\u7684\u8ba1\u5212\uff1a\u5355\u8bcd\u4e66\u8fc7\u6ee4\u3001\u751f\u5355\u8bcd\u5b66\u4e60\uff08\u6309\u4e66\uff09\u3001\u5c0f\u8bf4\u96c6\u9605\u8bfb\u3001\u5176\u4ed6\u4efb\u52a1\u6570\u91cf\u3002"
                     "\u914d\u7f6e\u5373\u9ed8\u8ba4\uff1b\u70b9\u5e95\u90e8\u300c\u751f\u6210\u4eca\u65e5\u8ba1\u5212\u300d\u7acb\u5373\u751f\u6210\uff0c\u751f\u6210\u540e\u4ecd\u53ef\u5728\u5361\u7247\u4e0a\u73b0\u573a\u8c03\u6574\u3002")
        cap.setWordWrap(True)
        cap.setStyleSheet("font-size:14px; color:#94a3b8;")
        lay.addWidget(cap, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background:transparent; border:none; }")
        inner = QWidget()
        il = QVBoxLayout(inner)
        il.setContentsMargins(0, 0, 0, 0)
        il.setSpacing(20)
        scroll.setWidget(inner)
        lay.addWidget(scroll, 1)

        cfg = ensure_config(self._ws)

        # \u2500\u25001. \u5355\u8bcd\u4e66\u8fc7\u6ee4\u63a8\u8fdb\uff08\u6309\u5355\u8bcd\u4e66\uff09\u2500\u2500
        wb_sec = self._section("\u5355\u8bcd\u4e66\u8fc7\u6ee4\u63a8\u8fdb\uff08\u6309\u5355\u8bcd\u4e66\u5206\u522b\u8bbe\u5b9a\u6570\u91cf\uff09")
        self._wb_plan_list = QVBoxLayout()
        self._wb_plan_list.setContentsMargins(0, 0, 0, 0)
        self._wb_plan_list.setSpacing(8)
        wb_sec.body.addLayout(self._wb_plan_list)
        add_btn = QPushButton("+ \u6dfb\u52a0\u5355\u8bcd\u4e66\u6761\u76ee")
        add_btn.setMinimumHeight(36)
        add_btn.setCursor(Qt.PointingHandCursor)
        add_btn.setStyleSheet(el_theme.btn_ghost_qss())
        add_btn.clicked.connect(lambda: self._add_wb_plan_row())
        add_row = QHBoxLayout()
        add_row.setContentsMargins(0, 0, 0, 0)
        add_row.addWidget(add_btn, 0)
        add_row.addStretch(1)
        wb_sec.body.addLayout(add_row)
        il.addWidget(wb_sec.frame)
        for p in (cfg.get("wordbook_plans") or []):
            self._add_wb_plan_row(p)

        # \u2500\u25002. \u751f\u5355\u8bcd\u5b66\u4e60\uff08\u6309\u5355\u8bcd\u4e66\uff09\u2500\u2500
        nw_sec = self._section("\u751f\u5355\u8bcd\u5b66\u4e60\uff08\u6309\u5355\u8bcd\u4e66\uff1a\u6bcf\u672c\u4e66\u8bbe\u76ee\u6807\u91cf\uff0c\u5e76\u663e\u793a\u53ef\u5b66\u65b0\u8bcd\u6570\uff09")
        self._nw_list = QVBoxLayout()
        self._nw_list.setContentsMargins(0, 0, 0, 0)
        self._nw_list.setSpacing(8)
        nw_sec.body.addLayout(self._nw_list)
        add_nw = QPushButton("+ \u6dfb\u52a0\u5355\u8bcd\u4e66")
        add_nw.setMinimumHeight(36)
        add_nw.setCursor(Qt.PointingHandCursor)
        add_nw.setStyleSheet(el_theme.btn_ghost_qss())
        add_nw.clicked.connect(lambda: self._add_nw_row())
        nw_row = QHBoxLayout()
        nw_row.setContentsMargins(0, 0, 0, 0)
        nw_row.addWidget(add_nw, 0)
        nw_row.addStretch(1)
        nw_sec.body.addLayout(nw_row)
        il.addWidget(nw_sec.frame)
        nw_plans = cfg.get("new_words_plan") or []
        if nw_plans:
            for p in nw_plans:
                self._add_nw_row(p)
        else:
            for bid in (learning_wordbook_ids(self._ws) or []):
                self._add_nw_row({"book_id": bid, "count": 20})

        # \u2500\u25003. \u5c0f\u8bf4\u9605\u8bfb \u2500\u2500
        nov_sec = self._build_novel_section(cfg.get("novel_plan") or {})
        il.addWidget(nov_sec)

        # \u2500\u25004. \u5176\u4ed6\u4efb\u52a1\u6570\u91cf \u2500\u2500
        other = self._section("\u5176\u4ed6\u4efb\u52a1\u6570\u91cf")
        self._set_spins: Dict[str, QSpinBox] = {}
        ol = other.body
        ol.setSpacing(10)
        for d in TASK_DEFS:
            if d["kind"] in ("wordbook_filter", "new_words", "novel_read", "listening"):
                continue
            if d["kind"] == "mock":
                row = QHBoxLayout()
                row.setSpacing(10)
                name = QLabel("\u53e3\u8bed\u7ec3\u4e60")
                name.setStyleSheet("font-size:15px; color:#cbd5e1;")
                name.setMinimumWidth(150)
                row.addWidget(name, 0)
                row.addWidget(QLabel("Part1"), 0)
                s1 = QSpinBox(); s1.setRange(0, 9999); s1.setValue(int(cfg.get("mock_part1", 2)))
                s1.setMinimumHeight(30); s1.setStyleSheet(_SPIN_QSS)
                row.addWidget(s1, 0)
                row.addWidget(QLabel("Part2&3"), 0)
                s2 = QSpinBox(); s2.setRange(0, 9999); s2.setValue(int(cfg.get("mock_part23", 2)))
                s2.setMinimumHeight(30); s2.setStyleSheet(_SPIN_QSS)
                row.addWidget(s2, 0)
                self._set_spins["mock_part1"] = s1
                self._set_spins["mock_part23"] = s2
                row.addStretch(1)
                ol.addLayout(row)
                continue
            row = QHBoxLayout()
            row.setSpacing(10)
            name = QLabel(d["title"])
            name.setStyleSheet("font-size:15px; color:#cbd5e1;")
            name.setMinimumWidth(150)
            row.addWidget(name, 0)
            sp = QSpinBox()
            sp.setMinimum(0)
            sp.setMaximum(9999)
            sp.setValue(int(cfg.get(d["kind"], d["default"])))
            sp.setMinimumHeight(30)
            sp.setStyleSheet(_SPIN_QSS)
            self._set_spins[d["kind"]] = sp
            row.addWidget(sp, 0)
            unit = QLabel(d["unit"])
            unit.setStyleSheet("font-size:14px; color:#94a3b8;")
            row.addWidget(unit, 0)
            row.addStretch(1)
            ol.addLayout(row)
        il.addWidget(other.frame)

        il.addStretch(1)

        gen = QPushButton("\u751f\u6210\u4eca\u65e5\u8ba1\u5212")
        gen.setMinimumHeight(44)
        gen.setCursor(Qt.PointingHandCursor)
        gen.setStyleSheet(el_theme.btn_primary_qss())
        gen.clicked.connect(self._on_generate_plan)
        lay.addWidget(gen, 0)
'''

NEW_HELPERS = '''    def _section(self, title: str):
        frame = QFrame()
        frame.setStyleSheet("QFrame { background:#0b1220; border:none; }")
        v = QVBoxLayout(frame)
        v.setContentsMargins(14, 14, 14, 14)
        v.setSpacing(10)
        tl = QLabel(title)
        tl.setStyleSheet("font-size:17px; font-weight:800; color:#e2e8f0;")
        v.addWidget(tl, 0)
        body = QVBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(10)
        v.addLayout(body)

        class _Sec:
            pass
        sec = _Sec()
        sec.frame = frame
        sec.body = body
        return sec

    def _book_learnable_count(self, book: Dict[str, Any]) -> int:
        from app.apps.english_learning.model import _word_lemma_map
        words = book.get("words") or []
        learned = _word_lemma_map(self._ws)
        n = 0
        for w in words:
            lem = str(w).strip().lower()
            if lem and lem not in learned:
                n += 1
        return n

    def _add_nw_row(self, plan: Optional[Dict[str, Any]] = None) -> None:
        plan = plan or {"book_id": "", "count": 20}
        row = QFrame()
        row.setStyleSheet("QFrame { background:#111c30; border:none; }")
        rl = QHBoxLayout(row)
        rl.setContentsMargins(10, 8, 10, 8)
        rl.setSpacing(10)

        combo = QComboBox()
        combo.setMinimumHeight(32)
        combo.setMaximumWidth(240)
        combo.setStyleSheet(
            "QComboBox { background:#0b1220; color:#e2e8f0; border:1px solid #334155;"
            " border-radius:6px; padding:4px 8px; font-size:15px; }"
            "QAbstractItemView { background:#0b1220; color:#e2e8f0; }"
        )
        combo.addItem("\uff08\u9009\u62e9\u5355\u8bcd\u4e66\uff09", "")
        try:
            for b in (load_word_books() or []):
                if isinstance(b, dict) and b.get("id"):
                    combo.addItem(str(b.get("name", b["id"])), str(b["id"]))
        except Exception:
            pass
        idx = combo.findData(str(plan.get("book_id") or ""))
        if idx >= 0:
            combo.setCurrentIndex(idx)
        rl.addWidget(combo, 0)

        info = QLabel("")
        info.setStyleSheet("font-size:13px; color:#64748b;")
        rl.addWidget(info, 0)
        rl.addStretch(1)

        sp = QSpinBox()
        sp.setMinimum(0)
        sp.setMaximum(9999)
        sp.setValue(int(plan.get("count", 20)))
        sp.setMinimumHeight(32)
        sp.setStyleSheet(_SPIN_QSS)
        rl.addWidget(sp, 0)
        cnt_lab = QLabel("\u8bcd")
        cnt_lab.setStyleSheet("font-size:14px; color:#94a3b8;")
        rl.addWidget(cnt_lab, 0)

        del_btn = QPushButton("\u5220\u9664")
        del_btn.setMinimumHeight(32)
        del_btn.setCursor(Qt.PointingHandCursor)
        del_btn.setStyleSheet(el_theme.btn_ghost_qss())
        rl.addWidget(del_btn, 0)

        row._combo = combo
        row._spin = sp
        row._info = info
        self._nw_list.addWidget(row)

        def _refresh_info(_=None):
            bid = str(combo.currentData() or "")
            if not bid:
                info.setText("")
                return
            try:
                for b in (load_word_books() or []):
                    if isinstance(b, dict) and str(b.get("id")) == bid:
                        nn = self._book_learnable_count(b)
                        info.setText("\u53ef\u5b66\u65b0\u8bcd %d" % nn)
                        sp.setMaximum(max(1, nn) if nn > 0 else 9999)
                        break
            except Exception:
                pass
        combo.currentIndexChanged.connect(_refresh_info)
        _refresh_info()
        del_btn.clicked.connect(lambda: self._remove_nw_row(row))

    def _remove_nw_row(self, row: QWidget) -> None:
        self._nw_list.removeWidget(row)
        row.deleteLater()

    def _build_novel_section(self, plan: Dict[str, Any]) -> QWidget:
        sec = self._section("\u5c0f\u8bf4\u9605\u8bfb\uff08\u9009\u62e9\u5c0f\u8bf4\u5e76\u8bbe\u5b9a\u9605\u8bfb\u7ae0\u6570\uff09")
        sel = QHBoxLayout()
        sel.setContentsMargins(0, 0, 0, 0)
        sel.setSpacing(10)
        lab = QLabel("\u5c0f\u8bf4")
        lab.setStyleSheet("font-size:15px; color:#cbd5e1;")
        lab.setMinimumWidth(150)
        sel.addWidget(lab, 0)
        combo = QComboBox()
        combo.setMinimumHeight(32)
        combo.setMaximumWidth(280)
        combo.setStyleSheet(
            "QComboBox { background:#0b1220; color:#e2e8f0; border:1px solid #334155;"
            " border-radius:6px; padding:4px 8px; font-size:15px; }"
            "QAbstractItemView { background:#0b1220; color:#e2e8f0; }"
        )
        combo.addItem("\uff08\u9009\u62e9\u5c0f\u8bf4\uff09", "")
        try:
            for ndata in (load_novel_list(self._ws) or []):
                if isinstance(ndata, dict) and ndata.get("book_id"):
                    combo.addItem(str(ndata.get("title", ndata["book_id"])), str(ndata["book_id"]))
        except Exception:
            pass
        idx = combo.findData(str(plan.get("book_id") or ""))
        if idx >= 0:
            combo.setCurrentIndex(idx)
        sel.addWidget(combo, 0)
        sel.addStretch(1)
        sec.body.addLayout(sel)

        crow = QHBoxLayout()
        crow.setContentsMargins(0, 0, 0, 0)
        crow.setSpacing(10)
        cl = QLabel("\u9605\u8bfb\u7ae0\u6570")
        cl.setStyleSheet("font-size:15px; color:#cbd5e1;")
        cl.setMinimumWidth(150)
        crow.addWidget(cl, 0)
        sp = QSpinBox()
        sp.setMinimum(1)
        sp.setMaximum(999)
        sp.setValue(int(plan.get("chapters", 1)))
        sp.setMinimumHeight(32)
        sp.setStyleSheet(_SPIN_QSS)
        crow.addWidget(sp, 0)
        crow.addWidget(QLabel("\u7ae0"), 0)
        crow.addStretch(1)
        sec.body.addLayout(crow)

        self._novel_combo = combo
        self._novel_chapter_spin = sp
        return sec.frame

    def _on_generate_plan(self) -> None:
        self._save_settings()
        cfg = ensure_config(self._ws)
        tasks: List[Dict[str, Any]] = []

        for p in (cfg.get("wordbook_plans") or []):
            bid = str(p.get("book_id") or "")
            if not bid:
                continue
            cnt = int(p.get("count", 0))
            if cnt <= 0:
                continue
            bname = p.get("book_name") or bid
            tasks.append({
                "id": "t_wordbook_filter_%s" % bid, "kind": "wordbook_filter",
                "title": "%s \u63a8\u8fdb" % bname, "unit": "\u8bcd", "target": cnt, "done": 0,
                "note": "\u6765\u6e90\u5355\u8bcd\u4e66\uff1a%s" % bname, "book_id": bid, "selected": [],
            })

        for p in (cfg.get("new_words_plan") or []):
            bid = str(p.get("book_id") or "")
            cnt = int(p.get("count", 0))
            if not bid or cnt <= 0:
                continue
            bname = p.get("book_name") or bid
            tasks.append({
                "id": "t_new_words_%s" % bid, "kind": "new_words",
                "title": "%s \u751f\u5355\u8bcd" % bname, "unit": "\u8bcd", "target": cnt, "done": 0,
                "note": "\u5355\u8bcd\u4e66\uff1a%s" % bname, "book_id": bid, "book_name": bname, "selected": [],
            })

        nv = cfg.get("novel_plan") or {}
        novel_id = str(nv.get("book_id") or "")
        if novel_id:
            novel_name = ""
            try:
                for ndata in (load_novel_list(self._ws) or []):
                    if ndata.get("book_id") == novel_id:
                        novel_name = ndata.get("title", "")
                        break
            except Exception:
                pass
            chapters = max(1, int(nv.get("chapters", 1)))
            tasks.append({
                "id": "t_novel_read", "kind": "novel_read", "title": "\u5c0f\u8bf4\u9605\u8bfb",
                "unit": "\u7ae0", "target": chapters, "done": 0,
                "note": ("\u6765\u6e90\uff1a%s" % novel_name) if novel_name else "",
                "source": "novel", "novel_id": novel_id, "chapter": 1, "selected": [],
            })

        for d in TASK_DEFS:
            if d["kind"] in ("wordbook_filter", "new_words", "novel_read", "listening"):
                continue
            kind = d["kind"]
            title = d["title"]
            unit = d["unit"]
            if kind == "mock":
                s1 = self._set_spins.get("mock_part1")
                s2 = self._set_spins.get("mock_part23")
                p1 = max(0, int(s1.value())) if s1 is not None else 0
                p23 = max(0, int(s2.value())) if s2 is not None else 0
                tasks.append({
                    "id": "t_mock", "kind": "mock", "title": title, "unit": unit,
                    "target": p1 + p23, "done": 0, "part1": 0, "part23": 0,
                    "part1_target": p1, "part23_target": p23,
                    "note": "\u53e3\u8bed\u7ec3\u4e60\uff1aPart1 \u4e0e Part2&3 \u5206\u5f00\u8ba1\u6570\uff08\u5f55\u97f3\u6309 Part \u5f52\u5c5e\uff09\u3002",
                    "selected": [],
                })
                continue
            if kind == "essay":
                n = max(0, int(self._set_spins[d["kind"]].value()))
                topics = []
                for _ in range(n):
                    tp = _pick_essay_topic(self._ws)
                    if tp and tp not in topics:
                        topics.append(tp)
                tasks.append({
                    "id": "t_essay", "kind": "essay", "title": title, "unit": unit,
                    "target": n, "done": 0, "topic": topics[0] if topics else "",
                    "topics": topics,
                    "note": "\u4f5c\u6587\u9898\u76ee\u5df2\u5728\u751f\u6210\u65f6\u9009\u5b9a\uff0c\u53ef\u76f4\u63a5\u53bb\u5199\u4f5c\u6216\u91cd\u65b0\u968f\u673a\u9009\u9898\u3002",
                    "selected": [],
                })
                continue
            n = max(0, int(self._set_spins[d["kind"]].value()))
            note = ""
            if kind == "sentence_review":
                note = "\u4f1a/\u4e0d\u4f1a\u590d\u4e60\uff0c\u4f1a\u5219\u8ba1\u5165\u5b8c\u6210\u5e76\u79fb\u9664"
            elif kind == "app_words":
                note = "\u5e94\u7528\u52a0\u5f3a\u578b\uff08\u7ea2\u661f\u8bcd\uff09\u4f18\u5148"
            elif kind == "news_read":
                note = "\u9700\u505a\u6279\u6ce8\u624d\u7b97\u9605\u8bfb"
            tasks.append({
                "id": "t_%s" % kind, "kind": kind, "title": title, "unit": unit,
                "target": n, "done": 0, "note": note, "selected": [],
            })

        generate_plan(self._ws, tasks, self._on_save)
        self._stack.setCurrentWidget(self._main_page)
        self.refresh()
        self.plan_changed.emit()
'''

NEW_SAVE = '''    def _save_settings(self) -> None:
        cfg = ensure_config(self._ws)
        if "mock" in cfg:
            del cfg["mock"]
        for k, sp in self._set_spins.items():
            cfg[k] = int(sp.value())
        plans = []
        for i in range(self._wb_plan_list.count()):
            item = self._wb_plan_list.itemAt(i)
            row = item.widget() if item else None
            if not row or not hasattr(row, "_combo"):
                continue
            bid = str(row._combo.currentData() or "")
            if not bid:
                continue
            plans.append({
                "book_id": bid,
                "book_name": row._combo.currentText(),
                "count": int(row._spin.value()),
            })
        cfg["wordbook_plans"] = plans
        nw = []
        nwl = getattr(self, "_nw_list", None)
        if nwl is not None:
            for i in range(nwl.count()):
                item = nwl.itemAt(i)
                row = item.widget() if item else None
                if not row or not hasattr(row, "_combo"):
                    continue
                bid = str(row._combo.currentData() or "")
                if not bid:
                    continue
                nw.append({
                    "book_id": bid,
                    "book_name": row._combo.currentText(),
                    "count": int(row._spin.value()),
                })
        cfg["new_words_plan"] = nw
        nv_id = ""
        nv_ch = 1
        if getattr(self, "_novel_combo", None) is not None:
            nv_id = str(self._novel_combo.currentData() or "")
        if getattr(self, "_novel_chapter_spin", None) is not None:
            nv_ch = int(self._novel_chapter_spin.value())
        cfg["novel_plan"] = {"book_id": nv_id, "chapters": nv_ch}
        for old in ("new_words_book", "novel_id"):
            cfg.pop(old, None)
        if callable(self._on_save):
            self._on_save()
        self.plan_changed.emit()
'''

COMMENT_GEN = '''    # \u2500\u2500 \u751f\u6210\uff08\u7edf\u4e00\u5728\u8bbe\u7f6e\u9875\u5185\u5b8c\u6210\uff09\u2500\u2500
'''

COMMENT_DIALOG = '''# DailyPlanGenerateDialog \u5df2\u79fb\u9664\uff1a\u751f\u6210\u903b\u8f91\u5df2\u5408\u5e76\u5230 ComprehensiveDailyPlanPage \u7684\u7edf\u4e00\u300c\u751f\u6210\u4eca\u65e5\u8ba1\u5212\u300d\u9875
'''

# HEADER
s = replace_region(s, '        self._btn_settings = QPushButton("\u9ed8\u8ba4\u8bbe\u7f6e")', '        ml.addLayout(head, 0)', NEW_HEADER)
# SETTINGS
s = replace_region(s, '    def _build_settings_page(self) -> None:', '    def _mk_src_setting_row', NEW_SETTINGS)
# HELPERS (replace _mk_src_setting_row method)
s = replace_region(s, '    def _mk_src_setting_row', '    def _add_wb_plan_row', NEW_HELPERS)
# SAVE
s = replace_region(s, '    def _save_settings(self) -> None:', '    # \u2500\u2500 \u751f\u6210 \u2500\u2500', NEW_SAVE)
# ON_GEN
s = replace_region(s, '    # \u2500\u2500 \u751f\u6210 \u2500\u2500', '    # \u2500\u2500 \u6d3b\u52a8\u57cb\u70b9', COMMENT_GEN)
# DIALOG
s = replace_region(s, 'class DailyPlanGenerateDialog(QDialog):', '# \u2500\u2500 \u644a\u4f4d\u9009\u62e9\u5f39\u7a97', COMMENT_DIALOG)

open(DP, "w", encoding="utf-8").write(s)

# reading_home: add working load_novel_list
rh = open(RH, encoding="utf-8").read()
if "def load_novel_list" not in rh:
    rh += '''

def load_novel_list(ws=None):
    """\u8fd4\u56de\u300c\u6211\u6536\u85cf\u7684\u5c0f\u8bf4\u300d\u5217\u8868\uff0c\u4f9b\u6bcf\u65e5\u8ba1\u5212\u7b49\u573a\u666f\u9009\u62e9\u3002"""
    out = []
    try:
        from app.apps.english_learning.widgets.reading_novel import Library
        lib = Library()
        favs = set()
        rd = (ws or {}).get("reading", {}) if ws else {}
        if isinstance(rd, dict):
            favs = set(str(x) for x in (rd.get("novel_favs") or []))
        for rec in lib.list_online_books():
            b = rec.get("book", {}) or {}
            bid = b.get("book_id")
            if not bid:
                continue
            if favs and str(bid) not in favs:
                continue
            title = b.get("title_cn") or b.get("title_en") or b.get("title") or bid
            out.append({"book_id": str(bid), "title": str(title), "kind": "online"})
        for rec in lib.list_local_books():
            bid = rec.get("book_id")
            if not bid:
                continue
            if favs and str(bid) not in favs:
                continue
            out.append({"book_id": str(bid), "title": str(rec.get("title") or bid), "kind": "local"})
    except Exception:
        pass
    return out
'''
    open(RH, "w", encoding="utf-8").write(rh)

print("REWRITE_OK")
