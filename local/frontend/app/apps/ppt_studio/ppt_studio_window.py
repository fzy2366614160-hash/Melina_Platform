"""PPT Studio 主窗口（embedded 于 MainWindow 中间栈）。"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

from PySide2.QtCore import Qt, Signal
from PySide2.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QMessageBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.apps.ppt_studio.agent.ppt_agent_context import default_agent_context
from app.apps.ppt_studio.model.project_model import PptProject, new_project_id
from app.apps.ppt_studio.ppt_studio_theme import ppt_global_qss
from app.apps.ppt_studio.services.designer import PptDesignerService
from app.apps.ppt_studio.services.image_workspace import ImageWorkspaceService
from app.apps.ppt_studio.services.ppt_parser import parse_pptx_to_project
from app.apps.ppt_studio.services.ppt_renderer import render_project_to_pptx
from app.apps.ppt_studio.services.project_store import ProjectStore
from app.apps.ppt_studio.services.template_extractor import extract_layouts_from_pptx
from app.apps.ppt_studio.ui.image_workspace_dialog import ImageWorkspaceDialog
from app.apps.ppt_studio.ui.ppt_editor_page import PptEditorPage
from app.apps.ppt_studio.ui.ppt_header_bar import PptHeaderBar
from app.apps.ppt_studio.ui.ppt_home_page import PptHomePage
from app.apps.ppt_studio.ui.ppt_left_sidebar import PptLeftSidebar
from app.apps.ppt_studio.ui.ppt_placeholder_dialog import PptPlaceholderDialog
from app.apps.ppt_studio.ui.ppt_status_bar import PptStatusBar
from app.apps.ppt_studio.ui.template_drawer import TemplateDrawer
from app.common.storage import JsonStorage, default_ppt_studio_workspace


class _MainWorkspaceHost(QWidget):
    """首页主区：Home 内容 + 模板 Drawer overlay。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("pptMainHost")
        self._stack = QStackedWidget(self)
        self._drawer = TemplateDrawer(self)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self._stack, 1)

    def stack(self) -> QStackedWidget:
        return self._stack

    def drawer(self) -> TemplateDrawer:
        return self._drawer

    def resizeEvent(self, event) -> None:  # type: ignore[override]
        super().resizeEvent(event)
        self._drawer.resize_event_parent()


class PptStudioWindow(QWidget):
    """PPT Studio 唯一主工作区：首页 ↔ 编辑模式（QStackedWidget）。"""

    projectFocusChanged = Signal()
    editModeChanged = Signal(bool)

    _IDX_HOME = 0
    _IDX_EDITOR = 1

    def __init__(
        self,
        workspace: Dict[str, Any],
        storage: JsonStorage,
        parent=None,
        *,
        embedded: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("pptStudioRoot")
        self.setWindowTitle("PPT Studio")
        if embedded:
            self.setWindowFlags(Qt.Widget)
        self._storage = storage
        self._workspace = default_ppt_studio_workspace()
        if isinstance(workspace, dict):
            self._workspace.update(workspace)
        self._project_store = ProjectStore(storage)
        self._designer = PptDesignerService()
        self._current_project: Optional[PptProject] = None
        self._image_dialog: Optional[ImageWorkspaceDialog] = None
        self._in_edit_mode = False
        self._build_ui()
        self._wire_signals()
        self.refresh_ui()

    def _build_ui(self) -> None:
        self.setStyleSheet(ppt_global_qss())

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self._mode_stack = QStackedWidget()

        home_shell = QWidget()
        home_lay = QVBoxLayout(home_shell)
        home_lay.setContentsMargins(0, 0, 0, 0)
        home_lay.setSpacing(0)

        self._header = PptHeaderBar()
        home_lay.addWidget(self._header)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self._sidebar = PptLeftSidebar()
        body.addWidget(self._sidebar)
        self._main_host = _MainWorkspaceHost()
        self._home = PptHomePage()
        self._main_host.stack().addWidget(self._home)
        body.addWidget(self._main_host, 1)
        body_w = QWidget()
        body_w.setLayout(body)
        home_lay.addWidget(body_w, 1)
        self._status = PptStatusBar()
        home_lay.addWidget(self._status)

        self._mode_stack.addWidget(home_shell)

        self._editor = PptEditorPage()
        self._mode_stack.addWidget(self._editor)

        root.addWidget(self._mode_stack, 1)
        self._mode_stack.setCurrentIndex(self._IDX_HOME)

    def _wire_signals(self) -> None:
        drawer = self._main_host.drawer()

        self._header.new_project_clicked.connect(self._create_new_project)
        self._header.open_project_clicked.connect(self._open_pptx_file)
        self._header.import_document_clicked.connect(self._import_text_document)

        self._sidebar.recent_project_clicked.connect(self._on_recent_project_clicked)
        self._sidebar.view_more_projects_clicked.connect(self._show_project_list_hint)
        self._sidebar.template_category_clicked.connect(drawer.open_drawer)

        self._home.mode_free_clicked.connect(lambda: self._enter_with_new("AI 自由创作"))
        self._home.mode_matched_clicked.connect(lambda: self._enter_with_new("匹配式生成"))
        self._home.mode_edit_existing_clicked.connect(self._open_pptx_file)
        self._home.quick_blank_clicked.connect(self._create_new_project)
        self._home.quick_import_clicked.connect(self._import_text_document)
        self._home.quick_image_workspace_clicked.connect(self._open_image_workspace)
        self._home.quick_select_template_clicked.connect(lambda: drawer.open_drawer("all", "全部模板"))
        self._home.quick_asset_search_clicked.connect(lambda: self._show_phase_hint("AI 素材检索", 5))
        self._home.view_more_templates_clicked.connect(lambda: drawer.open_drawer("all", "全部模板"))
        self._home.recommended_template_clicked.connect(lambda name: drawer.open_drawer("all", name))

        self._editor.back_to_home_requested.connect(self.exit_edit_mode)
        self._editor.ai_prompt_submitted.connect(self._on_ai_prompt)
        self._editor.add_slide_requested.connect(self._on_add_slide)
        self._editor.delete_slide_requested.connect(self._on_delete_slide)
        self._editor.export_requested.connect(self._export_pptx)

    def _create_new_project(self) -> None:
        project = self._project_store.create_blank("新建演示文稿")
        self._load_and_enter(project)

    def _enter_with_new(self, title: str) -> None:
        project = self._project_store.create_blank(title)
        self._load_and_enter(project)

    def _load_and_enter(self, project: PptProject) -> None:
        self._current_project = project
        self.set_project_focus(project.id, project.title)
        self._editor.load_project(project)
        self._mode_stack.setCurrentIndex(self._IDX_EDITOR)
        if not self._in_edit_mode:
            self._in_edit_mode = True
            self.editModeChanged.emit(True)

    def enter_edit_mode(self, title: str = "新建演示文稿") -> None:
        """兼容旧接口：进入编辑页。"""
        pid = str(self._workspace.get("current_project_id") or "").strip()
        project = self._project_store.load(pid) if pid else None
        if project is None:
            project = self._project_store.create_blank(title)
        self._load_and_enter(project)

    def exit_edit_mode(self) -> None:
        if self._current_project:
            self._project_store.save(self._current_project)
        if not self._in_edit_mode:
            self._mode_stack.setCurrentIndex(self._IDX_HOME)
            return
        self._mode_stack.setCurrentIndex(self._IDX_HOME)
        self._in_edit_mode = False
        self.editModeChanged.emit(False)
        self.refresh_ui()

    def is_edit_mode(self) -> bool:
        return self._in_edit_mode

    def agent_chat_host_layout(self):
        if self._in_edit_mode:
            return self._editor.chat_host_layout()
        return None

    def agent_chat_spacer(self):
        if self._in_edit_mode:
            return self._editor.chat_spacer()
        return None

    def select_chat_tab(self) -> None:
        if self._in_edit_mode:
            self._editor.select_chat_tab()

    def hideEvent(self, event) -> None:  # type: ignore[override]
        if self._in_edit_mode:
            self.exit_edit_mode()
        super().hideEvent(event)

    def _open_pptx_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "打开 PPT", "", "PowerPoint (*.pptx);;所有文件 (*.*)"
        )
        if not path:
            return
        try:
            pid = new_project_id()
            assets_dir = os.path.join(self._project_store.project_dir(pid), "assets")
            project = parse_pptx_to_project(path, project_id=pid, assets_dir=assets_dir)
            rel = self._project_store.copy_source_pptx(project.id, path)
            project.source_path = rel
            project.meta["editor_state"] = "loaded"
            self._project_store.save(project)
            self._load_and_enter(project)
        except Exception as exc:
            QMessageBox.warning(self, "打开失败", str(exc))

    def _import_text_document(self, kind: str = "txt") -> None:
        filters = {
            "txt": "文本文件 (*.txt)",
            "word": "Word 文档 (*.docx)",
            "pdf": "PDF 文档 (*.pdf)",
        }
        path, _ = QFileDialog.getOpenFileName(
            self, "导入文档", "", filters.get(kind, "所有文件 (*.*)")
        )
        if not path:
            return
        try:
            text = self._read_document_text(path, kind)
            project = self._project_store.create_blank(os.path.splitext(os.path.basename(path))[0])
            pool = self._image_pool(project.id)
            self._designer.apply_plan_to_project(
                project,
                self._designer.plan_from_text(text, title=project.title),
                replace=True,
                image_pool=pool,
            )
            self._project_store.save(project)
            self._load_and_enter(project)
        except Exception as exc:
            QMessageBox.warning(self, "导入失败", str(exc))

    def _read_document_text(self, path: str, kind: str) -> str:
        ext = os.path.splitext(path)[1].lower()
        if ext == ".txt" or kind == "txt":
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                return f.read()
        raise RuntimeError(f"Phase 2 暂仅支持 .txt 导入（收到 {ext}）")

    def _on_ai_prompt(self, prompt: str) -> None:
        if not self._current_project:
            return
        pool = self._image_pool(self._current_project.id)
        idx = self._editor.current_slide_index()

        if self._current_project.slide_count > 0 and any(
            k in prompt for k in ("改成", "修改", "替换", "加一张", "科技风", "精简", "扩展")
        ):
            self._designer.edit_current_slide(
                self._current_project, idx, prompt, image_pool=pool
            )
        else:
            self._designer.generate_slides_from_prompt(
                self._current_project, prompt, image_pool=pool
            )

        self._project_store.save(self._current_project)
        self._editor.load_project(self._current_project)
        self._editor.mark_dirty(True)
        self.projectFocusChanged.emit()

    def _on_add_slide(self) -> None:
        if not self._current_project:
            return
        self._designer.generate_slides_from_prompt(
            self._current_project,
            "新页面：待补充内容",
            image_pool=self._image_pool(self._current_project.id),
        )
        self._project_store.save(self._current_project)
        self._editor.load_project(self._current_project)

    def _on_delete_slide(self) -> None:
        if not self._current_project or self._current_project.slide_count == 0:
            return
        idx = self._editor.current_slide_index()
        if 0 <= idx < len(self._current_project.slides):
            del self._current_project.slides[idx]
            self._current_project.reindex_slides()
            self._project_store.save(self._current_project)
            self._editor.load_project(self._current_project)

    def _export_pptx(self) -> None:
        if not self._current_project:
            return
        default_path = self._project_store.export_pptx_path(self._current_project.id)
        path, _ = QFileDialog.getSaveFileName(
            self, "导出 PPT", default_path, "PowerPoint (*.pptx)"
        )
        if not path:
            return
        try:
            render_project_to_pptx(self._current_project, path)
            QMessageBox.information(self, "导出成功", f"已保存至：\n{path}")
        except Exception as exc:
            QMessageBox.warning(self, "导出失败", str(exc))

    def _image_pool(self, project_id: str) -> List[str]:
        svc = ImageWorkspaceService(self._project_store.project_dir(project_id))
        return svc.available_paths()

    def _show_phase_hint(self, action: str, phase: int, extra: str = "") -> None:
        msg = f"「{action}」将在 Phase {phase} 实现。"
        if extra:
            msg += f"\n{extra}"
        dlg = PptPlaceholderDialog(action, msg, self)
        dlg.exec_()

    def _show_project_list_hint(self) -> None:
        projects = self._project_store.list_projects()
        if not projects:
            self._show_phase_hint("项目库", 2, "当前尚无已保存项目。")
            return
        lines = "\n".join(f"• {p['title']} ({p['slide_count']} 页)" for p in projects[:10])
        dlg = PptPlaceholderDialog("项目库", f"最近项目：\n{lines}\n\n点击左侧最近项目可打开。", self)
        dlg.exec_()

    def _open_image_workspace(self) -> None:
        project_id = str(self._workspace.get("current_project_id") or "").strip()
        if not project_id and self._current_project:
            project_id = self._current_project.id
        if not project_id:
            project = self._project_store.create_blank("图片工作区")
            project_id = project.id
            self.set_project_focus(project_id, project.title)
            self._current_project = project

        if self._image_dialog is None:
            self._image_dialog = ImageWorkspaceDialog(self)
        self._image_dialog.set_project_dir(self._project_store.project_dir(project_id))
        self._image_dialog.show()
        self._image_dialog.raise_()
        self._image_dialog.activateWindow()

    def _on_recent_project_clicked(self, project_id: str, title: str) -> None:
        if project_id.startswith("demo_"):
            self._enter_with_new(title)
            return
        project = self._project_store.load(project_id)
        if project is None:
            self._enter_with_new(title)
            return
        self._load_and_enter(project)

    def refresh_ui(self) -> None:
        stored = self._project_store.list_projects()
        recent = [{"id": p["id"], "title": p["title"]} for p in stored[:20]]
        if recent:
            self._workspace["recent_projects"] = recent
        elif isinstance(self._workspace.get("recent_projects"), list):
            recent = self._workspace["recent_projects"]
        self._sidebar.set_recent_projects(recent)

        if self._in_edit_mode:
            return
        pid = str(self._workspace.get("current_project_id") or "").strip()
        if pid:
            title = str(self._workspace.get("current_project_title") or "未命名")
            proj = self._project_store.load(pid)
            slide_count = proj.slide_count if proj else 0
            self._status.set_project_info(title=title, pages=slide_count)
        else:
            self._status.set_demo_stats()

    def workspace(self) -> Dict[str, Any]:
        return dict(self._workspace)

    def save_workspace(self) -> None:
        self._storage.save_ppt_studio_workspace(self._workspace)

    def agent_chat_key(self) -> str:
        return str(self.agent_context_for_agent().get("chat_key") or "")

    def agent_context_for_agent(self) -> Dict[str, Any]:
        ctx = default_agent_context(self._workspace, self._current_project)
        if self._in_edit_mode:
            ctx["plain_text"] = (
                str(ctx.get("plain_text") or "")
                + "\n\n【当前视图】PPT 编辑器 · 可在右侧 Chat 页签与 PPT 助手对话。"
            )
        return ctx

    def agent_refresh(self) -> None:
        pid = str(self._workspace.get("current_project_id") or "").strip()
        if pid:
            project = self._project_store.load(pid)
            if project and self._in_edit_mode:
                self._current_project = project
                self._editor.load_project(project)
        self.refresh_ui()

    def set_project_focus(self, project_id: str, project_title: str = "") -> None:
        self._workspace["current_project_id"] = str(project_id or "").strip()
        self._workspace["current_project_title"] = str(project_title or "").strip()
        recent: List[Dict[str, Any]] = []
        raw = self._workspace.get("recent_projects")
        if isinstance(raw, list):
            recent = [x for x in raw if isinstance(x, dict)]
        entry = {"id": project_id, "title": project_title}
        recent = [entry] + [x for x in recent if str(x.get("id", "")) != project_id]
        self._workspace["recent_projects"] = recent[:20]
        self.save_workspace()
        self.refresh_ui()
        self.projectFocusChanged.emit()

    def clear_project_focus(self) -> None:
        self._workspace["current_project_id"] = ""
        self._workspace["current_project_title"] = ""
        self.save_workspace()
        self.refresh_ui()
        self.projectFocusChanged.emit()

    def import_template_pptx(self, path: str) -> None:
        """导入模板 pptx → layout 库。"""
        project_id = str(self._workspace.get("current_project_id") or "").strip()
        if not project_id:
            return
        layouts_dir = self._project_store.layouts_dir(project_id)
        extract_layouts_from_pptx(path, save_dir=layouts_dir)
