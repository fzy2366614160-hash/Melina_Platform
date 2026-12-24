"""pptx → Slide Structure Model 解析（含视觉层）。"""

from __future__ import annotations

import os
from typing import Any, Iterable, List, Optional, Tuple

from app.apps.ppt_studio.model.project_model import PptProject, new_project_id
from app.apps.ppt_studio.model.slide_model import (
    ElementKind,
    SlideElement,
    SlideStructure,
    SlideType,
    new_element_id,
    new_slide_id,
)
from app.apps.ppt_studio.services.ppt_visual import (
    extract_fill,
    extract_line,
    extract_slide_background,
    extract_text_style,
    save_shape_image,
    shape_auto_name,
    shape_has_visual,
    _try_picture_fill_path,
)

try:
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    from pptx.util import Emu

    _HAS_PPTX = True
except ImportError:
    _HAS_PPTX = False


def _emu_to_pct(value: int, total: int) -> float:
    if total <= 0:
        return 0.0
    return round(float(value) / float(total) * 100.0, 2)


def _iter_shapes(shapes) -> Iterable[Any]:
    for shape in shapes:
        yield shape
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _iter_shapes(shape.shapes)


def _shape_text(shape) -> str:
    try:
        if shape.shape_type == MSO_SHAPE_TYPE.TABLE:
            rows: List[str] = []
            for row in shape.table.rows:
                cells = [str(cell.text or "").strip() for cell in row.cells]
                line = " | ".join(c for c in cells if c)
                if line:
                    rows.append(line)
            return "\n".join(rows).strip()

        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            parts: List[str] = []
            for child in shape.shapes:
                t = _shape_text(child)
                if t:
                    parts.append(t)
            return "\n".join(parts).strip()

        direct = str(getattr(shape, "text", "") or "").strip()
        if direct:
            return direct

        if getattr(shape, "has_text_frame", False):
            tf = shape.text_frame
            full = str(getattr(tf, "text", "") or "").strip()
            if full:
                return full
            parts: List[str] = []
            for para in tf.paragraphs:
                line = str(getattr(para, "text", "") or "").strip()
                if not line:
                    line = "".join(str(getattr(run, "text", "") or "") for run in para.runs).strip()
                if line:
                    parts.append(line)
            return "\n".join(parts).strip()
    except Exception:
        pass
    return ""


def _shape_bbox_pct(shape, slide_width: int, slide_height: int) -> Tuple[float, float, float, float]:
    try:
        left = int(shape.left or 0)
        top = int(shape.top or 0)
        width = int(shape.width or 0)
        height = int(shape.height or 0)
        return (
            _emu_to_pct(left, slide_width),
            _emu_to_pct(top, slide_height),
            _emu_to_pct(width, slide_width),
            _emu_to_pct(height, slide_height),
        )
    except Exception:
        return 5.0, 10.0, 90.0, 15.0


def _infer_element_kind(text: str, area_ratio: float, is_picture: bool, shape) -> ElementKind:
    if is_picture:
        return ElementKind.IMAGE
    if not text:
        return ElementKind.SHAPE

    try:
        if getattr(shape, "is_placeholder", False):
            ph_name = str(shape.placeholder_format.type).lower()
            if "title" in ph_name and "subtitle" not in ph_name:
                return ElementKind.TITLE
            if "subtitle" in ph_name:
                return ElementKind.SUBTITLE
            if "body" in ph_name or "content" in ph_name:
                return ElementKind.BODY
    except Exception:
        pass

    lines = [x for x in text.split("\n") if x.strip()]
    if len(lines) == 1 and len(text) <= 40 and area_ratio < 0.15:
        return ElementKind.TITLE
    if len(lines) == 1 and len(text) <= 80 and area_ratio < 0.10:
        return ElementKind.SUBTITLE
    return ElementKind.BODY


def _infer_slide_type(
    index: int,
    total: int,
    title: str,
    body: str,
    has_image: bool,
    title_lower: str,
) -> SlideType:
    if index == 0:
        return SlideType.COVER
    if index == total - 1 and total > 1:
        if any(k in title_lower for k in ("谢谢", "thank", "结束", "q&a", "问答")):
            return SlideType.ENDING
    if any(k in title_lower for k in ("目录", "contents", "agenda", "大纲")):
        return SlideType.TOC
    if any(k in title_lower for k in ("图表", "chart", "数据", "统计")):
        return SlideType.CHART
    if has_image:
        return SlideType.IMAGE_TEXT
    return SlideType.CONTENT


def _collect_slide_texts(elements: List[SlideElement]) -> Tuple[str, str]:
    title_text = ""
    body_parts: List[str] = []
    for el in elements:
        if not el.text.strip():
            continue
        if el.kind == ElementKind.TITLE and not title_text:
            title_text = el.text.strip()
        elif el.kind in (ElementKind.SUBTITLE, ElementKind.BODY):
            body_parts.append(el.text.strip())
        elif el.kind not in (ElementKind.IMAGE, ElementKind.SHAPE) and not title_text:
            title_text = el.text.strip().split("\n")[0]
        elif el.kind == ElementKind.SHAPE and el.text.strip():
            body_parts.append(el.text.strip())

    if not title_text:
        for el in elements:
            if el.text.strip() and el.kind != ElementKind.SHAPE:
                title_text = el.text.strip().split("\n")[0]
                break
    return title_text, "\n\n".join(body_parts)


def _shape_key(shape) -> Tuple[int, int, int, int, str]:
    try:
        return (
            int(shape.left or 0),
            int(shape.top or 0),
            int(shape.width or 0),
            int(shape.height or 0),
            str(getattr(shape, "shape_type", "")),
        )
    except Exception:
        return (0, 0, 0, 0, "")


def _collect_all_shapes(slide) -> List[Tuple[Any, str, int]]:
    """合并 master / layout / slide 形状（模板装饰多在 master/layout）。"""
    seen: set = set()
    out: List[Tuple[Any, str, int]] = []
    z = 0

    def add(shape, source: str) -> None:
        nonlocal z
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            return
        key = _shape_key(shape)
        if key in seen:
            return
        seen.add(key)
        out.append((shape, source, z))
        z += 1

    try:
        master = slide.slide_layout.slide_master
        for shape in _iter_shapes(master.shapes):
            if getattr(shape, "is_placeholder", False):
                continue
            add(shape, "master")
    except Exception:
        pass

    try:
        for shape in _iter_shapes(slide.slide_layout.shapes):
            if getattr(shape, "is_placeholder", False):
                continue
            add(shape, "layout")
    except Exception:
        pass

    for shape in _iter_shapes(slide.shapes):
        add(shape, "slide")

    return out


def _parse_shape_element(
    shape,
    *,
    slide_width: int,
    slide_height: int,
    assets_dir: str,
    slide_idx: int,
    shape_idx: int,
    z: int,
    source: str,
    slide_part,
) -> Optional[SlideElement]:
    is_picture = shape.shape_type == MSO_SHAPE_TYPE.PICTURE
    is_table = shape.shape_type == MSO_SHAPE_TYPE.TABLE
    text = "" if is_picture else _shape_text(shape)
    x, y, w, h = _shape_bbox_pct(shape, slide_width, slide_height)
    area_ratio = (w * h) / 10000.0

    fill_meta = extract_fill(getattr(shape, "fill", None))
    if fill_meta.get("type") == "picture" and slide_part is not None:
        pic_path = _try_picture_fill_path(
            shape.fill, slide_part, assets_dir, f"s{slide_idx}_f{shape_idx}"
        )
        if pic_path:
            fill_meta["image_path"] = pic_path
    line_meta = extract_line(getattr(shape, "line", None))
    has_visual = shape_has_visual(fill_meta, line_meta, is_picture)

    if not text and not is_picture and not is_table and not has_visual:
        return None

    kind = _infer_element_kind(text, area_ratio, is_picture, shape)
    image_path = ""
    if is_picture:
        image_path = save_shape_image(shape, assets_dir, f"s{slide_idx}_p{shape_idx}")
        if not image_path:
            return None

    text_style = extract_text_style(shape) if text else {}
    meta: dict = {
        "z": z,
        "source": source,
        "shape_type": str(getattr(shape, "shape_type", "")),
        "auto_shape": shape_auto_name(shape),
        "fill": fill_meta,
        "line": line_meta,
        "text_style": text_style,
    }

    align = "left"
    if kind in (ElementKind.TITLE, ElementKind.SUBTITLE):
        align = "center"
    if text_style.get("align"):
        align = "center" if "CENTER" in str(text_style["align"]).upper() else "left"

    return SlideElement(
        id=new_element_id(),
        kind=kind,
        text=text,
        image_path=image_path,
        x=x,
        y=y,
        width=w,
        height=h,
        align=align,
        meta=meta,
    )


def parse_pptx_to_project(
    pptx_path: str,
    *,
    project_id: str = "",
    title: str = "",
    assets_dir: str = "",
) -> PptProject:
    if not _HAS_PPTX:
        raise RuntimeError("缺少 python-pptx 依赖，请安装: pip install python-pptx")

    path = str(pptx_path or "").strip()
    if not path or not os.path.isfile(path):
        raise FileNotFoundError(f"找不到 PPT 文件: {path}")

    prs = Presentation(path)
    slide_width = int(prs.slide_width or Emu(9144000))
    slide_height = int(prs.slide_height or Emu(6858000))
    total = len(prs.slides)

    pid = str(project_id or new_project_id())
    if not assets_dir:
        assets_dir = os.path.join(os.path.dirname(path), f".ppt_assets_{pid}")
    os.makedirs(assets_dir, exist_ok=True)

    base_title = str(title or "").strip() or os.path.splitext(os.path.basename(path))[0]
    project = PptProject(
        id=pid,
        title=base_title,
        source_path=path,
        slides=[],
        meta={"editor_state": "loaded", "source_filename": os.path.basename(path), "assets_dir": assets_dir},
    )

    for idx, slide in enumerate(prs.slides):
        elements: List[SlideElement] = []
        has_image = False
        bg = extract_slide_background(slide, assets_dir, idx)

        all_shapes = _collect_all_shapes(slide)
        for shape_idx, (shape, source, z) in enumerate(all_shapes):
            el = _parse_shape_element(
                shape,
                slide_width=slide_width,
                slide_height=slide_height,
                assets_dir=assets_dir,
                slide_idx=idx,
                shape_idx=shape_idx,
                z=z,
                source=source,
                slide_part=slide.part,
            )
            if el is None:
                continue
            elements.append(el)
            if el.kind == ElementKind.IMAGE and el.image_path:
                has_image = True

        elements.sort(key=lambda e: int((e.meta or {}).get("z", 0)))

        title_text, body_text = _collect_slide_texts(elements)
        slide_type = _infer_slide_type(
            idx, total, title_text, body_text, has_image, title_text.lower()
        )

        notes = ""
        try:
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                notes = slide.notes_slide.notes_text_frame.text or ""
        except Exception:
            notes = ""

        layout_name = ""
        try:
            layout_name = str(getattr(slide.slide_layout, "name", "") or "")
        except Exception:
            layout_name = ""

        project.slides.append(
            SlideStructure(
                id=new_slide_id(),
                index=idx,
                slide_type=slide_type,
                title=title_text,
                body=body_text,
                notes=notes.strip(),
                layout_id=layout_name,
                elements=elements,
                background=bg,
            )
        )

    project.meta["slide_count"] = len(project.slides)
    return project
