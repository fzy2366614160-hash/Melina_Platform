"""PPT Designer — 文本 → Outline → Slide Plan → Layout 分配。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from app.apps.ppt_studio.model.layout_model import BUILTIN_LAYOUTS, LayoutTemplate
from app.apps.ppt_studio.model.project_model import PptProject
from app.apps.ppt_studio.model.slide_model import (
    ElementKind,
    SlideElement,
    SlideStructure,
    SlideType,
    new_element_id,
    new_slide_id,
)
from app.apps.ppt_studio.services.ppt_renderer import _apply_layout


@dataclass
class SlidePlanItem:
    slide_type: SlideType
    title: str
    body: str = ""
    layout_id: str = ""
    image_id: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "slide_type": self.slide_type.value,
            "title": self.title,
            "body": self.body,
            "layout_id": self.layout_id,
            "image_id": self.image_id,
        }


@dataclass
class SlidePlan:
    """Designer Agent 输出：结构化分页方案。"""

    outline_title: str
    items: List[SlidePlanItem] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "outline_title": self.outline_title,
            "items": [x.to_dict() for x in self.items],
        }


class PptDesignerService:
    """Phase 2：规则型 Designer（后续可接 LLM Agent）。"""

    def __init__(self, layouts: Optional[List[LayoutTemplate]] = None) -> None:
        self._layouts = list(layouts or BUILTIN_LAYOUTS)

    def plan_from_text(self, text: str, *, title: str = "") -> SlidePlan:
        """Step 1-3：文本分析 → 分页 → Layout 分配。"""
        raw = str(text or "").strip()
        doc_title = str(title or "").strip() or self._extract_title(raw)
        sections = self._split_sections(raw)
        items: List[SlidePlanItem] = []

        items.append(
            SlidePlanItem(
                slide_type=SlideType.COVER,
                title=doc_title,
                body="AI 辅助演示文稿",
                layout_id=self._pick_layout(SlideType.COVER).id,
            )
        )

        if len(sections) > 1:
            toc_body = "\n".join(f"• {s['title']}" for s in sections)
            items.append(
                SlidePlanItem(
                    slide_type=SlideType.TOC,
                    title="目录",
                    body=toc_body,
                    layout_id=self._pick_layout(SlideType.TOC).id,
                )
            )

        for sec in sections:
            chunks = self._chunk_body(sec.get("body", ""))
            if not chunks:
                chunks = [sec.get("body", "")]
            for i, chunk in enumerate(chunks):
                st = SlideType.IMAGE_TEXT if i == 0 and len(chunks) == 1 and len(chunk) < 200 else SlideType.CONTENT
                items.append(
                    SlidePlanItem(
                        slide_type=st,
                        title=sec["title"] if i == 0 else f"{sec['title']}（续）",
                        body=chunk,
                        layout_id=self._pick_layout(st).id,
                    )
                )

        items.append(
            SlidePlanItem(
                slide_type=SlideType.ENDING,
                title="谢谢",
                body="Q & A",
                layout_id=self._pick_layout(SlideType.ENDING).id,
            )
        )
        return SlidePlan(outline_title=doc_title, items=items)

    def apply_plan_to_project(
        self,
        project: PptProject,
        plan: SlidePlan,
        *,
        replace: bool = True,
        image_pool: Optional[List[str]] = None,
    ) -> PptProject:
        """Step 4-5：图片匹配 + 写入 Slide Structure Model。"""
        used_images: set[str] = set()
        for slide in project.slides:
            for iid in slide.image_ids:
                used_images.add(iid)

        new_slides: List[SlideStructure] = [] if replace else list(project.slides)
        start_index = 0 if replace else len(project.slides)

        for offset, item in enumerate(plan.items):
            layout = self._layout_by_id(item.layout_id) or self._pick_layout(item.slide_type)
            image_id = item.image_id
            if not image_id and image_pool:
                image_id = self._match_image(item, image_pool, used_images)

            slide = SlideStructure(
                id=new_slide_id(),
                index=start_index + offset,
                slide_type=item.slide_type,
                title=item.title,
                body=item.body,
                layout_id=layout.id,
                image_ids=[image_id] if image_id else [],
            )
            slide.elements = _apply_layout(slide, layout)
            if image_id:
                for el in slide.elements:
                    if el.kind == ElementKind.IMAGE:
                        el.image_path = image_id
            new_slides.append(slide)

        project.slides = new_slides
        project.reindex_slides()
        project.meta["editor_state"] = "generated"
        return project

    def edit_current_slide(
        self,
        project: PptProject,
        slide_index: int,
        instruction: str,
        *,
        image_pool: Optional[List[str]] = None,
    ) -> SlideStructure:
        """状态 C：AI 编辑当前页（规则型改写）。"""
        if slide_index < 0 or slide_index >= len(project.slides):
            raise IndexError("幻灯片索引无效")
        slide = project.slides[slide_index]
        instr = str(instruction or "").strip().lower()

        if any(k in instr for k in ("科技", "tech", "现代", "简约")):
            slide.meta["style"] = "tech"
            if not slide.title.endswith(" · Tech"):
                slide.title = f"{slide.title} · Tech"

        if any(k in instr for k in ("图片", "image", "配图", "插图")):
            slide.slide_type = SlideType.IMAGE_TEXT
            layout = self._pick_layout(SlideType.IMAGE_TEXT)
            slide.layout_id = layout.id
            pool = list(image_pool or [])
            img = self._match_image_from_pool(slide, pool, set())
            if img:
                slide.image_ids = [img]

        if any(k in instr for k in ("精简", "缩短", "简洁")):
            if slide.body:
                lines = [x.strip() for x in slide.body.split("\n") if x.strip()]
                slide.body = "\n".join(lines[:3])

        if any(k in instr for k in ("扩展", "详细", "补充")) and slide.body:
            slide.body = slide.body + "\n\n（AI 扩展要点）\n• 进一步说明\n• 补充案例"

        layout = self._layout_by_id(slide.layout_id) or self._pick_layout(slide.slide_type)
        slide.elements = _apply_layout(slide, layout)
        for el in slide.elements:
            if el.kind == ElementKind.IMAGE and slide.image_ids:
                el.image_path = slide.image_ids[0]
        project.touch()
        return slide

    def generate_slides_from_prompt(
        self,
        project: PptProject,
        prompt: str,
        *,
        image_pool: Optional[List[str]] = None,
    ) -> PptProject:
        """空白 PPT：用户输入「这一页要讲什么」→ 生成页面。"""
        raw = str(prompt or "").strip()
        if not raw:
            return project

        if project.slide_count == 0:
            plan = self.plan_from_text(raw, title=project.title)
            return self.apply_plan_to_project(project, plan, replace=True, image_pool=image_pool)

        # 已有 PPT：追加一页或编辑当前页
        item = SlidePlanItem(
            slide_type=SlideType.CONTENT,
            title=self._extract_title(raw) or "新页面",
            body=raw,
            layout_id=self._pick_layout(SlideType.CONTENT).id,
        )
        layout = self._layout_by_id(item.layout_id) or self._pick_layout(item.slide_type)
        slide = SlideStructure(
            id=new_slide_id(),
            index=project.slide_count,
            slide_type=item.slide_type,
            title=item.title,
            body=item.body,
            layout_id=layout.id,
        )
        img = self._match_image(item, list(image_pool or []), set())
        if img:
            slide.image_ids = [img]
            slide.slide_type = SlideType.IMAGE_TEXT
            layout = self._pick_layout(SlideType.IMAGE_TEXT)
            slide.layout_id = layout.id
        slide.elements = _apply_layout(slide, layout)
        for el in slide.elements:
            if el.kind == ElementKind.IMAGE and slide.image_ids:
                el.image_path = slide.image_ids[0]
        project.slides.append(slide)
        project.reindex_slides()
        project.meta["editor_state"] = "loaded"
        return project

    def _pick_layout(self, slide_type: SlideType) -> LayoutTemplate:
        for ly in self._layouts:
            if ly.slide_type == slide_type:
                return ly
        return self._layouts[0]

    def _layout_by_id(self, layout_id: str) -> Optional[LayoutTemplate]:
        for ly in self._layouts:
            if ly.id == layout_id:
                return ly
        return None

    def _extract_title(self, text: str) -> str:
        lines = [x.strip() for x in text.split("\n") if x.strip()]
        if not lines:
            return "演示文稿"
        first = lines[0]
        if len(first) <= 40:
            return first
        return first[:40] + "…"

    def _split_sections(self, text: str) -> List[Dict[str, str]]:
        lines = [x.strip() for x in text.split("\n") if x.strip()]
        if not lines:
            return [{"title": "概述", "body": text}]

        sections: List[Dict[str, str]] = []
        current_title = ""
        current_body: List[str] = []

        heading_re = re.compile(r"^(#{1,3}\s+|第[一二三四五六七八九十\d]+[章节部分]\s*[:：.]?\s*|\d+[.)]\s*)")

        for line in lines:
            if heading_re.match(line):
                if current_title or current_body:
                    sections.append({"title": current_title or "章节", "body": "\n".join(current_body)})
                current_title = heading_re.sub("", line).strip() or line
                current_body = []
            else:
                if not current_title:
                    current_title = line[:30]
                    current_body = [line] if len(line) > 30 else []
                else:
                    current_body.append(line)

        if current_title or current_body:
            sections.append({"title": current_title or "章节", "body": "\n".join(current_body)})

        if not sections:
            return [{"title": self._extract_title(text), "body": text}]
        return sections

    def _chunk_body(self, body: str, max_chars: int = 280) -> List[str]:
        body = str(body or "").strip()
        if not body:
            return []
        if len(body) <= max_chars:
            return [body]
        paragraphs = [p.strip() for p in body.split("\n\n") if p.strip()]
        chunks: List[str] = []
        buf = ""
        for p in paragraphs:
            if len(buf) + len(p) + 2 <= max_chars:
                buf = (buf + "\n\n" + p).strip()
            else:
                if buf:
                    chunks.append(buf)
                buf = p
        if buf:
            chunks.append(buf)
        return chunks or [body[:max_chars]]

    def _match_image(
        self,
        item: SlidePlanItem,
        pool: List[str],
        used: set[str],
    ) -> str:
        if item.slide_type not in (SlideType.IMAGE_TEXT, SlideType.COVER):
            return ""
        return self._match_image_from_pool_text(
            f"{item.title} {item.body}", pool, used
        )

    def _match_image_from_pool(
        self,
        slide: SlideStructure,
        pool: List[str],
        used: set[str],
    ) -> str:
        return self._match_image_from_pool_text(
            f"{slide.title} {slide.body}", pool, used
        )

    def _match_image_from_pool_text(
        self,
        text: str,
        pool: List[str],
        used: set[str],
    ) -> str:
        """弱绑定：按文件名关键词简单匹配，匹配失败则丢弃。"""
        keywords = [x for x in re.split(r"\W+", text.lower()) if len(x) >= 2][:8]
        best = ""
        best_score = 0
        for path in pool:
            if path in used:
                continue
            name = path.lower()
            score = sum(1 for k in keywords if k in name)
            if score > best_score:
                best_score = score
                best = path
        if best:
            used.add(best)
        return best
