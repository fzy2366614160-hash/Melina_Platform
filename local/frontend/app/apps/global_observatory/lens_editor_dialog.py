"""编辑望远镜：关注点、分类树、当前镜头的数据源、导入导出。"""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from PySide2.QtCore import Qt
from PySide2.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.apps.global_observatory import theme as go_theme
from app.apps.global_observatory.subscription_manager_dialog import _UrlTestThread
from app.apps.global_observatory.subscriptions import (
    SOURCE_KIND_OPTIONS,
    load_subscriptions_file,
    normalize_subscription,
    save_subscriptions_file,
    source_kind_label,
    validate_subscription_url,
)
from app.common.shared_modules import load
from app.common.typography import FONT_BODY, FONT_XS, label_css

_ROLE_ID = Qt.UserRole + 1
_ROLE_SYS = Qt.UserRole + 2


def _lines(text: str) -> List[str]:
    raw = str(text or "").replace("，", "\n").replace(",", "\n")
    out: List[str] = []
    seen = set()
    for line in raw.splitlines():
        key = line.strip()
        if not key or key.casefold() in seen:
            continue
        seen.add(key.casefold())
        out.append(key)
    return out


class LensEditorDialog(QDialog):
    """关闭并接受后，调用方按 fetch_after_save 决定是否抓取。"""

    def __init__(
        self,
        lenses_path: str,
        subscriptions_path: str,
        active_lens_id: str,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("望远镜")
        self.resize(960, 700)
        self.setStyleSheet(go_theme.dialog_qss())
        self._lenses_path = lenses_path
        self._subs_path = subscriptions_path
        self._mod = load("observatory_lens")
        self._doc = self._mod.load_lenses(lenses_path)
        loaded = load_subscriptions_file(subscriptions_path)
        self._subs: List[Dict[str, Any]] = list(loaded.get("subscriptions") or [])
        self._initial_active = str(self._doc.get("active_lens_id") or "world-news")
        self._editing_id = active_lens_id if self._mod.find_lens(self._doc, active_lens_id) else self._initial_active
        self.fetch_after_save = False
        self._filling = False
        self._url_test_thread: Optional[_UrlTestThread] = None
        self._build()
        self._refill_picker(fill=True)

    def _lens(self) -> Dict[str, Any]:
        found = self._mod.find_lens(self._doc, self._editing_id)
        if isinstance(found, dict):
            return found
        return self._mod.active_lens(self._doc)

    def _build(self) -> None:
        lay = QVBoxLayout(self)
        hint = QLabel("数据源的启用开关只影响这一架望远镜。另一架望远镜里的同一网址是另一条记录。")
        hint.setWordWrap(True)
        hint.setStyleSheet(label_css(FONT_BODY, go_theme.MUTED))
        lay.addWidget(hint)

        bar = QHBoxLayout()
        self.picker = QComboBox()
        self.picker.setMinimumWidth(220)
        self.picker.currentIndexChanged.connect(self._on_pick_lens)
        bar.addWidget(self.picker, 1)
        btn_new = QPushButton("新建")
        btn_new.clicked.connect(self._new_lens)
        btn_del = QPushButton("删除")
        btn_del.clicked.connect(self._delete_lens)
        bar.addWidget(btn_new)
        bar.addWidget(btn_del)
        self.use_check = QCheckBox("保存后切换阅读到这架望远镜")
        self.use_check.setStyleSheet(label_css(FONT_XS, go_theme.MUTED))
        bar.addWidget(self.use_check)
        lay.addLayout(bar)

        tabs = QTabWidget()
        tabs.addTab(self._build_focus_tab(), "关注点")
        tabs.addTab(self._build_source_tab(), "数据源")
        lay.addWidget(tabs, 1)

        tools = QHBoxLayout()
        btn_import = QPushButton("导入")
        btn_import.clicked.connect(self._import_lens)
        btn_export = QPushButton("导出")
        btn_export.clicked.connect(self._export_lens)
        btn_starter = QPushButton("填入模板源")
        btn_starter.setToolTip("把这架望远镜自带的模板源复制进来，默认停用。")
        btn_starter.clicked.connect(self._add_starter_sources)
        tools.addWidget(btn_import)
        tools.addWidget(btn_export)
        tools.addWidget(btn_starter)
        tools.addStretch(1)
        lay.addLayout(tools)

        box = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        box.accepted.connect(self._save_and_close)
        box.rejected.connect(self.reject)
        lay.addWidget(box)

    def _build_focus_tab(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        self.lens_id_label = QLabel("")
        self.lens_id_label.setStyleSheet(label_css(FONT_XS, go_theme.DIM))
        self.name_edit = QLineEdit()
        self.legacy_note = QLabel("这架望远镜沿用原来的时事分类规则，关键词不拦截条目。")
        self.legacy_note.setWordWrap(True)
        self.legacy_note.setStyleSheet(label_css(FONT_XS, go_theme.DIM))
        self.keywords_edit = QPlainTextEdit()
        self.keywords_edit.setPlaceholderText("每行一个关键词。标题或摘要命中才入库。")
        self.keywords_edit.setMinimumHeight(120)
        self.exclude_edit = QPlainTextEdit()
        self.exclude_edit.setPlaceholderText("每行一个排除词。命中则不入库。")
        self.exclude_edit.setMinimumHeight(88)
        form.addRow("id", self.lens_id_label)
        form.addRow("名称", self.name_edit)
        form.addRow("", self.legacy_note)
        form.addRow("关键词", self.keywords_edit)
        form.addRow("排除词", self.exclude_edit)

        tree_host = QWidget()
        tree_lay = QVBoxLayout(tree_host)
        tree_lay.setContentsMargins(0, 0, 0, 0)
        tree_bar = QHBoxLayout()
        for label, slot in (
            ("添加", self._add_category),
            ("添加子类", self._add_child_category),
            ("重命名", self._rename_category),
            ("删除", self._delete_category),
        ):
            btn = QPushButton(label)
            btn.clicked.connect(slot)
            tree_bar.addWidget(btn)
        tree_bar.addStretch(1)
        tree_lay.addLayout(tree_bar)
        self.cat_tree = QTreeWidget()
        self.cat_tree.setHeaderHidden(True)
        tree_lay.addWidget(self.cat_tree, 1)
        note = QLabel("「未分类」不能删除。模型对不上主题时条目进这里，不会被丢掉。")
        note.setWordWrap(True)
        note.setStyleSheet(label_css(FONT_XS, go_theme.DIM))
        tree_lay.addWidget(note)
        form.addRow("分类", tree_host)
        return page

    def _build_source_tab(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        note = QLabel(
            "层决定来源上限：学术是证据，开源是可复现，厂商是工程参考，社区和公众号是信号。"
            "来源类型可以是新闻、微信、GitHub、测评、经验。微信和 GitHub 只接受公开 RSS/Atom 地址。"
            "整源放入会跳过关键词。"
        )
        note.setWordWrap(True)
        note.setStyleSheet(label_css(FONT_BODY, go_theme.MUTED))
        lay.addWidget(note)
        bar = QHBoxLayout()
        for label, slot in (
            ("新增", self._add_source),
            ("编辑", self._edit_source),
            ("删除", self._delete_source),
            ("测试 URL", self._test_source),
        ):
            btn = QPushButton(label)
            btn.clicked.connect(slot)
            bar.addWidget(btn)
        bar.addStretch(1)
        lay.addLayout(bar)
        self.source_table = QTableWidget(0, 11)
        self.source_table.setHorizontalHeaderLabels(
            ["名称", "来源类型", "层", "URL", "间隔(分)", "启用", "准入", "最近错误", "连续失败", "熔断", "测通"]
        )
        header = self.source_table.horizontalHeader()
        header.setSectionResizeMode(3, QHeaderView.Stretch)
        self.source_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.source_table.setSelectionMode(QTableWidget.SingleSelection)
        self.source_table.setEditTriggers(QTableWidget.NoEditTriggers)
        lay.addWidget(self.source_table, 1)
        return page

    def _refill_picker(self, *, fill: bool) -> None:
        self._filling = True
        self.picker.blockSignals(True)
        self.picker.clear()
        for lens in self._doc.get("lenses") or []:
            if isinstance(lens, dict):
                self.picker.addItem(str(lens.get("name") or "未命名"), str(lens.get("id") or ""))
        index = self.picker.findData(self._editing_id)
        if index < 0 and self.picker.count():
            index = 0
            self._editing_id = str(self.picker.itemData(0) or "")
        if index >= 0:
            self.picker.setCurrentIndex(index)
        self.picker.blockSignals(False)
        self._filling = False
        if fill:
            self._fill()

    def _on_pick_lens(self, _idx: int) -> None:
        if self._filling:
            return
        self._flush()
        self._editing_id = str(self.picker.currentData() or "")
        self._fill()

    def _fill(self) -> None:
        lens = self._lens()
        self._editing_id = str(lens.get("id") or self._editing_id)
        self._filling = True
        self.lens_id_label.setText(self._editing_id)
        self.name_edit.setText(str(lens.get("name") or ""))
        legacy = bool(lens.get("legacy_classifier"))
        self.legacy_note.setVisible(legacy)
        self.keywords_edit.setPlainText("\n".join(lens.get("keywords") or []))
        self.exclude_edit.setPlainText("\n".join(lens.get("exclude_keywords") or []))
        self._fill_tree(list(lens.get("categories") or []))
        self.use_check.setChecked(self._editing_id == self._initial_active)
        self._filling = False
        self._reload_sources()

    def _flush(self) -> None:
        if self._filling or not hasattr(self, "name_edit"):
            return
        lens = self._lens()
        updated = self._mod.normalize_lens(
            {
                **lens,
                "id": self._editing_id,
                "name": self.name_edit.text().strip() or lens.get("name") or "未命名望远镜",
                "keywords": _lines(self.keywords_edit.toPlainText()),
                "exclude_keywords": _lines(self.exclude_edit.toPlainText()),
                "categories": self._tree_categories(),
                "legacy_classifier": bool(lens.get("legacy_classifier")),
                "starter_sources": lens.get("starter_sources") or [],
            }
        )
        lenses = []
        for item in self._doc.get("lenses") or []:
            if isinstance(item, dict) and str(item.get("id") or "") == self._editing_id:
                lenses.append(updated)
            elif isinstance(item, dict):
                lenses.append(item)
        self._doc["lenses"] = lenses
        labels = self.picker
        index = labels.findData(self._editing_id)
        if index >= 0:
            labels.setItemText(index, str(updated.get("name") or ""))

    def _fill_tree(self, categories: List[Dict[str, Any]]) -> None:
        self.cat_tree.clear()

        def add(parent: Optional[QTreeWidgetItem], nodes: List[Dict[str, Any]]) -> None:
            for node in nodes:
                if not isinstance(node, dict):
                    continue
                item = QTreeWidgetItem(self.cat_tree if parent is None else parent)
                item.setText(0, str(node.get("name") or "未命名"))
                item.setData(0, _ROLE_ID, str(node.get("id") or ""))
                item.setData(0, _ROLE_SYS, bool(node.get("system")))
                children = node.get("children")
                if isinstance(children, list):
                    add(item, children)

        add(None, categories)
        self.cat_tree.expandToDepth(1)

    def _tree_categories(self) -> List[Dict[str, Any]]:
        def walk(item: QTreeWidgetItem) -> Dict[str, Any]:
            children = [walk(item.child(i)) for i in range(item.childCount())]
            return {
                "id": str(item.data(0, _ROLE_ID) or ""),
                "name": item.text(0).strip() or "未命名",
                "system": bool(item.data(0, _ROLE_SYS)),
                "children": children,
            }

        return [walk(self.cat_tree.topLevelItem(i)) for i in range(self.cat_tree.topLevelItemCount())]

    def _selected_category(self) -> Optional[QTreeWidgetItem]:
        return self.cat_tree.currentItem()

    def _add_category(self) -> None:
        name, ok = QInputDialog.getText(self, "添加分类", "名称")
        if not ok or not name.strip():
            return
        current = self._selected_category()
        parent = current.parent() if current is not None else None
        self._insert_category(parent, name.strip())

    def _add_child_category(self) -> None:
        current = self._selected_category()
        if current is None:
            QMessageBox.information(self, "分类", "先选中一个分类。")
            return
        if bool(current.data(0, _ROLE_SYS)):
            QMessageBox.information(self, "分类", "未分类下面不再嵌分类。")
            return
        name, ok = QInputDialog.getText(self, "添加子类", "名称")
        if not ok or not name.strip():
            return
        self._insert_category(current, name.strip())

    def _insert_category(self, parent: Optional[QTreeWidgetItem], name: str) -> None:
        item = QTreeWidgetItem(self.cat_tree if parent is None else parent)
        item.setText(0, name)
        item.setData(0, _ROLE_ID, "cat_" + uuid.uuid4().hex[:8])
        item.setData(0, _ROLE_SYS, False)
        if parent is not None:
            parent.setExpanded(True)
        self.cat_tree.setCurrentItem(item)

    def _rename_category(self) -> None:
        current = self._selected_category()
        if current is None:
            return
        if bool(current.data(0, _ROLE_SYS)):
            QMessageBox.information(self, "分类", "未分类的名称保持不变。")
            return
        name, ok = QInputDialog.getText(self, "重命名", "名称", text=current.text(0))
        if ok and name.strip():
            current.setText(0, name.strip())

    def _delete_category(self) -> None:
        current = self._selected_category()
        if current is None:
            return
        if bool(current.data(0, _ROLE_SYS)) or str(current.data(0, _ROLE_ID) or "") == "uncategorized":
            QMessageBox.information(self, "分类", "未分类不能删除。")
            return
        parent = current.parent()
        if parent is None:
            index = self.cat_tree.indexOfTopLevelItem(current)
            if index >= 0:
                self.cat_tree.takeTopLevelItem(index)
        else:
            parent.removeChild(current)

    def _visible_sources(self) -> List[Dict[str, Any]]:
        return [s for s in self._subs if self._mod.subscription_lens_id(s) == self._editing_id]

    def _reload_sources(self) -> None:
        rows = self._visible_sources()
        self.source_table.setRowCount(len(rows))
        for index, sub in enumerate(rows):
            values = [
                str(sub.get("name") or ""),
                source_kind_label(str(sub.get("source_kind") or "news")),
                self._mod.layer_label(str(sub.get("layer_id") or "")) or str(sub.get("layer_id") or ""),
                str(sub.get("url") or ""),
                str(int(sub.get("fetch_interval_minutes") or 30)),
                "是" if sub.get("enabled", True) else "否",
                "整源放入" if str(sub.get("admit") or "") == "all" else "关键词",
                str(sub.get("last_fetch_error") or "") or "—",
                str(int(sub.get("fail_streak") or 0)),
                "是" if self._mod.circuit_open(sub) else "否",
                "OK" if sub.get("last_url_test_ok") is True else ("失败" if sub.get("last_url_test_ok") is False else "—"),
            ]
            for col, text in enumerate(values):
                cell = QTableWidgetItem(text)
                if col == 0:
                    cell.setData(Qt.UserRole, str(sub.get("id") or ""))
                self.source_table.setItem(index, col, cell)
            err = str(sub.get("last_fetch_error") or "")
            if err:
                self.source_table.item(index, 7).setToolTip(err)

    def _selected_source(self) -> Optional[Dict[str, Any]]:
        selected = self.source_table.selectionModel().selectedRows()
        if not selected:
            return None
        cell = self.source_table.item(selected[0].row(), 0)
        if cell is None:
            return None
        sid = str(cell.data(Qt.UserRole) or "")
        for sub in self._subs:
            if str(sub.get("id") or "") == sid:
                return sub
        return None

    def _url_taken(self, url: str, *, exclude_id: str = "") -> bool:
        key = url.strip().casefold()
        for sub in self._visible_sources():
            if exclude_id and str(sub.get("id") or "") == exclude_id:
                continue
            if str(sub.get("url") or "").strip().casefold() == key:
                return True
        return False

    def _source_form(self, existing: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        dialog = QDialog(self)
        dialog.setWindowTitle("编辑数据源" if existing else "新增数据源")
        dialog.setStyleSheet(self.styleSheet())
        form = QFormLayout(dialog)
        name = QLineEdit(str(existing.get("name") or "") if existing else "")
        url = QLineEdit(str(existing.get("url") or "") if existing else "")
        kind = QComboBox()
        for key, lab in SOURCE_KIND_OPTIONS:
            kind.addItem(lab, key)
        if existing:
            kind_index = kind.findData(str(existing.get("source_kind") or "news"))
            if kind_index >= 0:
                kind.setCurrentIndex(kind_index)
        layer = QComboBox()
        for lid in self._mod.LAYER_IDS:
            layer.addItem(self._mod.layer_label(lid), lid)
        if existing:
            index = layer.findData(str(existing.get("layer_id") or "community"))
            if index >= 0:
                layer.setCurrentIndex(index)
        interval = QSpinBox()
        interval.setRange(5, 24 * 60)
        interval.setValue(int(existing.get("fetch_interval_minutes") or 30) if existing else 30)
        enabled = QCheckBox("启用（只影响这一架望远镜）")
        enabled.setChecked(bool(existing.get("enabled", True)) if existing else True)
        admit_all = QCheckBox("整源放入（不按关键词过滤）")
        admit_all.setChecked(str((existing or {}).get("admit") or "keyword") == "all")
        if bool(self._lens().get("legacy_classifier")) and existing is None:
            admit_all.setChecked(True)
        form.addRow("名称", name)
        form.addRow("URL", url)
        form.addRow("来源类型", kind)
        form.addRow("层", layer)
        form.addRow("抓取间隔(分)", interval)
        form.addRow("", enabled)
        form.addRow("", admit_all)
        test_label = QLabel("")
        test_label.setStyleSheet(label_css(FONT_XS, go_theme.MUTED))
        test_btn = QPushButton("测试连接")
        test_row = QHBoxLayout()
        test_row.addWidget(test_btn)
        test_row.addWidget(test_label, 1)
        test_host = QWidget()
        test_host.setLayout(test_row)
        form.addRow("", test_host)
        test_state: Dict[str, Any] = {
            "ok": existing.get("last_url_test_ok") if existing else None,
            "msg": str(existing.get("last_url_test_msg") or "") if existing else "",
            "at": str(existing.get("last_url_test_at") or "") if existing else "",
        }

        def run_test() -> None:
            target = url.text().strip()
            if not target:
                test_label.setText("请先填写 URL")
                return
            test_btn.setEnabled(False)
            test_label.setText("测试中…")
            thread = _UrlTestThread(target)
            self._url_test_thread = thread

            def done(ok: bool, msg: str) -> None:
                test_btn.setEnabled(True)
                test_label.setText(msg)
                test_state["ok"] = ok
                test_state["msg"] = msg
                test_state["at"] = datetime.now().isoformat(timespec="seconds")

            thread.done.connect(done)
            thread.start()

        test_btn.clicked.connect(run_test)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        if dialog.exec_() != QDialog.Accepted:
            return None
        if not name.text().strip():
            QMessageBox.warning(self, "数据源", "请填写名称。")
            return None
        url_error = validate_subscription_url(url.text(), str(kind.currentData() or "news"))
        if url_error:
            QMessageBox.warning(self, "数据源", url_error)
            return None
        exclude = str(existing.get("id") or "") if existing else ""
        if self._url_taken(url.text(), exclude_id=exclude):
            QMessageBox.warning(self, "数据源", "这个 URL 已经在当前望远镜里。")
            return None
        raw = {
            "id": exclude or str(uuid.uuid4()),
            "name": name.text().strip(),
            "url": url.text().strip(),
            "category": str(existing.get("category") or "global_news") if existing else "global_news",
            "enabled": enabled.isChecked(),
            "fetch_interval_minutes": interval.value(),
            "type": str(existing.get("type") or "news") if existing else "news",
            "bias": str(existing.get("bias") or "neutral") if existing else "neutral",
            "source_kind": str(kind.currentData() or "news"),
            "lens_id": self._editing_id,
            "layer_id": str(layer.currentData() or "community"),
            "admit": "all" if admit_all.isChecked() else "keyword",
            "fail_streak": int(existing.get("fail_streak") or 0) if existing else 0,
        }
        if existing:
            for key in ("last_fetch_at", "last_fetch_ok", "last_fetch_error"):
                if key in existing:
                    raw[key] = existing[key]
        if test_state["ok"] is not None:
            raw["last_url_test_ok"] = bool(test_state["ok"])
            raw["last_url_test_msg"] = str(test_state["msg"] or "")
            raw["last_url_test_at"] = str(test_state["at"] or "")
        elif existing:
            for key in ("last_url_test_ok", "last_url_test_msg", "last_url_test_at"):
                if key in existing:
                    raw[key] = existing[key]
        return normalize_subscription(raw)

    def _add_source(self) -> None:
        row = self._source_form(None)
        if row:
            self._subs.append(row)
            self._reload_sources()

    def _edit_source(self) -> None:
        current = self._selected_source()
        if current is None:
            QMessageBox.information(self, "数据源", "请先选择一行。")
            return
        row = self._source_form(current)
        if not row:
            return
        for index, sub in enumerate(self._subs):
            if str(sub.get("id") or "") == str(current.get("id") or ""):
                self._subs[index] = row
                break
        self._reload_sources()

    def _delete_source(self) -> None:
        current = self._selected_source()
        if current is None:
            QMessageBox.information(self, "数据源", "请先选择一行。")
            return
        self._subs = [s for s in self._subs if str(s.get("id") or "") != str(current.get("id") or "")]
        self._reload_sources()

    def _test_source(self) -> None:
        current = self._selected_source()
        if current is None:
            QMessageBox.information(self, "数据源", "请先选择一行。")
            return
        thread = _UrlTestThread(str(current.get("url") or ""))
        self._url_test_thread = thread

        def done(ok: bool, msg: str) -> None:
            current["last_url_test_ok"] = ok
            current["last_url_test_msg"] = msg
            current["last_url_test_at"] = datetime.now().isoformat(timespec="seconds")
            self._reload_sources()
            QMessageBox.information(self, "测试 URL", msg)

        thread.done.connect(done)
        thread.start()

    def _add_starter_sources(self) -> None:
        self._flush()
        starters = list(self._lens().get("starter_sources") or [])
        if not starters:
            QMessageBox.information(self, "模板源", "这架望远镜没有自带模板源。")
            return
        added = 0
        for row in starters:
            url = str(row.get("url") or "").strip()
            if not url or self._url_taken(url):
                continue
            self._subs.append(
                normalize_subscription(
                    {
                        "id": str(uuid.uuid4()),
                        "name": row.get("name") or "未命名",
                        "url": url,
                        "category": "global_news",
                        "enabled": False,
                        "fetch_interval_minutes": int(row.get("fetch_interval_minutes") or 180),
                        "type": row.get("type") or "news",
                        "bias": "neutral",
                        "lens_id": self._editing_id,
                        "layer_id": row.get("layer_id") or "community",
                        "admit": row.get("admit") or "keyword",
                    }
                )
            )
            added += 1
        self._reload_sources()
        QMessageBox.information(self, "模板源", f"已加入 {added} 条，默认停用。测通后再启用。")

    def _new_lens(self) -> None:
        name, ok = QInputDialog.getText(self, "新建望远镜", "名称")
        if not ok or not name.strip():
            return
        self._flush()
        lens = self._mod.normalize_lens(
            {"id": "lens-" + uuid.uuid4().hex[:8], "name": name.strip(), "legacy_classifier": False, "categories": []}
        )
        self._doc.setdefault("lenses", []).append(lens)
        self._editing_id = str(lens.get("id") or "")
        self._refill_picker(fill=True)

    def _delete_lens(self) -> None:
        if self._editing_id == "world-news":
            QMessageBox.information(self, "望远镜", "全球时事是默认望远镜，不能删除。")
            return
        answer = QMessageBox.question(self, "删除望远镜", "删除这架望远镜，并去掉只属于它的数据源？")
        if answer != QMessageBox.Yes:
            return
        self._doc["lenses"] = [
            lens for lens in (self._doc.get("lenses") or []) if str(lens.get("id") or "") != self._editing_id
        ]
        self._subs = [sub for sub in self._subs if self._mod.subscription_lens_id(sub) != self._editing_id]
        if self._initial_active == self._editing_id:
            self._initial_active = "world-news"
        self._editing_id = "world-news"
        self._refill_picker(fill=True)

    def _export_lens(self) -> None:
        self._flush()
        path, _selected = QFileDialog.getSaveFileName(self, "导出望远镜", "lens.json", "JSON (*.json)")
        if not path:
            return
        payload = self._mod.export_payload(self._lens(), self._subs)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)

    def _import_lens(self) -> None:
        path, _selected = QFileDialog.getOpenFileName(self, "导入望远镜", "", "JSON (*.json)")
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as handle:
                payload = json.load(handle)
        except (OSError, json.JSONDecodeError) as exc:
            QMessageBox.warning(self, "导入", f"无法读取文件：{exc}")
            return
        self._flush()
        try:
            doc, subs, report = self._mod.merge_import(self._doc, self._subs, payload)
        except self._mod.LensImportError as exc:
            QMessageBox.warning(self, "导入", "\n".join(exc.errors))
            return
        self._doc = doc
        self._subs = subs
        self._editing_id = str(report.get("lens_id") or self._editing_id)
        self._refill_picker(fill=True)
        QMessageBox.information(
            self,
            "导入",
            f"校验通过。新增数据源 {report.get('added', 0)} 条，跳过同镜头已有 URL {report.get('skipped', 0)} 条。保存后写入。",
        )

    def _save_and_close(self) -> None:
        self._flush()
        if self.use_check.isChecked():
            self._doc["active_lens_id"] = self._editing_id
        else:
            ids = {str(lens.get("id") or "") for lens in (self._doc.get("lenses") or []) if isinstance(lens, dict)}
            self._doc["active_lens_id"] = self._initial_active if self._initial_active in ids else "world-news"
        try:
            self._mod.save_lenses(self._lenses_path, self._doc)
            save_subscriptions_file(self._subs_path, {"version": 1, "subscriptions": self._subs})
        except OSError as exc:
            QMessageBox.warning(self, "保存", str(exc))
            return
        answer = QMessageBox.question(
            self,
            "望远镜已保存",
            "是否立即获取当前望远镜的数据？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        self.fetch_after_save = answer == QMessageBox.Yes
        self.accept()
