"""模板 pptx → layout 集合提取。"""

from __future__ import annotations

import json
import os
from typing import List

from app.apps.ppt_studio.model.layout_model import LayoutSlot, LayoutTemplate, new_layout_id
from app.apps.ppt_studio.model.slide_model import ElementKind, SlideType
from app.apps.ppt_studio.services.ppt_parser import _infer_element_kind, _infer_slide_type, _shape_bbox_pct, _shape_text

try:
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    from pptx.util import Emu

    _HAS_PPTX = True
except ImportError:
    _HAS_PPTX = False


_PLACEHOLDER_MAP = {
    ElementKind.TITLE: "{{TITLE}}",
    ElementKind.SUBTITLE: "{{SUBTITLE}}",
    ElementKind.BODY: "{{BODY}}",
    ElementKind.IMAGE: "{{IMAGE}}",
    ElementKind.SHAPE: "{{SHAPE}}",
    ElementKind.PLACEHOLDER: "{{PLACEHOLDER}}",
}


def extract_layouts_from_pptx(
    pptx_path: str,
    *,
    theme_id: str = "",
    save_dir: str = "",
) -> List[LayoutTemplate]:
    """从模板 pptx 提取 layout 结构（剥离内容，保留占位符）。"""
    if not _HAS_PPTX:
        raise RuntimeError("缺少 python-pptx 依赖")

    prs = Presentation(pptx_path)
    slide_width = int(prs.slide_width or Emu(9144000))
    slide_height = int(prs.slide_height or Emu(6858000))
    total = len(prs.slides)
    layouts: List[LayoutTemplate] = []

    for idx, slide in enumerate(prs.slides):
        slots: List[LayoutSlot] = []
        title_text = ""
        body_text = ""
        has_image = False

        for shape in slide.shapes:
            is_picture = shape.shape_type == MSO_SHAPE_TYPE.PICTURE
            text = "" if is_picture else _shape_text(shape)
            x, y, w, h = _shape_bbox_pct(shape, slide_width, slide_height)
            area_ratio = (w * h) / 10000.0
            kind = _infer_element_kind(text, area_ratio, is_picture)
            placeholder = _PLACEHOLDER_MAP.get(kind, "{{BODY}}")
            slots.append(
                LayoutSlot(
                    kind=kind,
                    placeholder=placeholder,
                    x=x,
                    y=y,
                    width=w,
                    height=h,
                    align="center" if kind in (ElementKind.TITLE, ElementKind.SUBTITLE) else "left",
                )
            )
            if kind == ElementKind.TITLE:
                title_text = text or title_text
            elif kind == ElementKind.BODY and text:
                body_text = (body_text + "\n" + text).strip()
            if is_picture:
                has_image = True

        layout_name = ""
        try:
            layout_name = str(getattr(slide.slide_layout, "name", "") or f"Layout {idx + 1}")
        except Exception:
            layout_name = f"Layout {idx + 1}"

        slide_type = _infer_slide_type(
            idx, total, title_text, body_text, has_image, title_text.lower()
        )
        layout = LayoutTemplate(
            id=new_layout_id(),
            name=layout_name,
            slide_type=slide_type,
            slots=slots,
            source_template_id=os.path.basename(pptx_path),
            theme_id=theme_id,
        )
        layouts.append(layout)

    if save_dir:
        os.makedirs(save_dir, exist_ok=True)
        manifest = [ly.to_dict() for ly in layouts]
        with open(os.path.join(save_dir, "layouts.json"), "w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)

    return layouts
