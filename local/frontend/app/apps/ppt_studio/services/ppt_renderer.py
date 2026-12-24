"""Slide Structure Model → pptx 渲染。"""

from __future__ import annotations

import os
from typing import List, Optional

from app.apps.ppt_studio.model.layout_model import BUILTIN_LAYOUTS, LayoutTemplate
from app.apps.ppt_studio.model.project_model import PptProject
from app.apps.ppt_studio.model.slide_model import ElementKind, SlideElement, SlideStructure

try:
    from pptx import Presentation
    from pptx.util import Inches, Pt

    _HAS_PPTX = True
except ImportError:
    _HAS_PPTX = False


def _pct_to_inches(pct: float, total_inches: float) -> float:
    return max(0.0, float(pct) / 100.0 * total_inches)


def _find_layout(layout_id: str, slide_type, layouts: List[LayoutTemplate]) -> Optional[LayoutTemplate]:
    for ly in layouts:
        if layout_id and ly.id == layout_id:
            return ly
    for ly in layouts:
        if ly.slide_type == slide_type:
            return ly
    return layouts[0] if layouts else None


def _apply_layout(slide: SlideStructure, layout: LayoutTemplate) -> List[SlideElement]:
    """按 layout 槽位生成元素（内容填充占位符）。"""
    elements: List[SlideElement] = []
    body_lines = [x.strip() for x in (slide.body or "").split("\n") if x.strip()]
    subtitle = body_lines[0] if body_lines else ""
    body_rest = "\n".join(body_lines[1:]) if len(body_lines) > 1 else (slide.body or "")

    for slot in layout.slots:
        text = ""
        image_path = ""
        if slot.placeholder == "{{TITLE}}":
            text = slide.title or slide.primary_title()
        elif slot.placeholder == "{{SUBTITLE}}":
            text = subtitle
        elif slot.placeholder == "{{BODY}}":
            text = body_rest or slide.body or ""
        elif slot.placeholder == "{{IMAGE}}":
            if slide.image_ids:
                image_path = slide.image_ids[0]
        elements.append(
            SlideElement(
                id=f"render_{slot.placeholder}",
                kind=slot.kind,
                text=text,
                image_path=image_path,
                x=slot.x,
                y=slot.y,
                width=slot.width,
                height=slot.height,
                align=slot.align,
            )
        )
    return elements


def render_project_to_pptx(
    project: PptProject,
    output_path: str,
    *,
    layouts: Optional[List[LayoutTemplate]] = None,
) -> str:
    """将 PptProject 渲染为 pptx 文件。"""
    if not _HAS_PPTX:
        raise RuntimeError("缺少 python-pptx 依赖")

    layout_lib = list(layouts or BUILTIN_LAYOUTS)
    prs = Presentation()
    slide_width_in = 13.333
    slide_height_in = 7.5

    for slide in project.slides:
        layout = _find_layout(slide.layout_id, slide.slide_type, layout_lib)
        elements = slide.elements if slide.elements else (
            _apply_layout(slide, layout) if layout else []
        )

        blank_layout = prs.slide_layouts[6] if len(prs.slide_layouts) > 6 else prs.slide_layouts[0]
        ppt_slide = prs.slides.add_slide(blank_layout)

        for el in elements:
            left = Inches(_pct_to_inches(el.x, slide_width_in))
            top = Inches(_pct_to_inches(el.y, slide_height_in))
            width = Inches(_pct_to_inches(el.width, slide_width_in))
            height = Inches(_pct_to_inches(el.height, slide_height_in))

            if el.kind == ElementKind.IMAGE and el.image_path and os.path.isfile(el.image_path):
                try:
                    ppt_slide.shapes.add_picture(el.image_path, left, top, width=width, height=height)
                    continue
                except Exception:
                    pass

            if el.text.strip():
                box = ppt_slide.shapes.add_textbox(left, top, width, height)
                tf = box.text_frame
                tf.word_wrap = True
                tf.text = el.text
                for para in tf.paragraphs:
                    if el.kind == ElementKind.TITLE:
                        para.font.size = Pt(28)
                        para.font.bold = True
                    elif el.kind == ElementKind.SUBTITLE:
                        para.font.size = Pt(18)
                    else:
                        para.font.size = Pt(14)

    out = str(output_path or "").strip()
    if not out:
        raise ValueError("output_path 不能为空")
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    prs.save(out)
    return out
