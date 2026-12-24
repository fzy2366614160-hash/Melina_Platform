"""pptx 视觉属性提取：背景、填充、图片。"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional, Tuple
from uuid import uuid4

try:
    from pptx.dml.color import RGBColor
    from pptx.enum.dml import MSO_COLOR_TYPE, MSO_FILL_TYPE, MSO_THEME_COLOR
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    _HAS_PPTX = True
except ImportError:
    _HAS_PPTX = False


def _safe_int(val, default: int = 0) -> int:
    try:
        return int(val)
    except Exception:
        return default


def rgb_to_hex(rgb) -> str:
    if rgb is None:
        return ""
    try:
        if isinstance(rgb, RGBColor):
            return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"
        s = str(rgb)
        if len(s) == 6:
            return f"#{s}"
    except Exception:
        pass
    return ""


def _color_from_format(cf) -> str:
    try:
        if cf is None:
            return ""
        if cf.type == MSO_COLOR_TYPE.RGB:
            return rgb_to_hex(cf.rgb)
        if cf.type == MSO_COLOR_TYPE.SCHEME:
            theme_map = {
                MSO_THEME_COLOR.ACCENT_1: "#4472C4",
                MSO_THEME_COLOR.ACCENT_2: "#ED7D31",
                MSO_THEME_COLOR.ACCENT_3: "#A5A5A5",
                MSO_THEME_COLOR.ACCENT_4: "#FFC000",
                MSO_THEME_COLOR.ACCENT_5: "#5B9BD5",
                MSO_THEME_COLOR.ACCENT_6: "#70AD47",
                MSO_THEME_COLOR.DARK_1: "#000000",
                MSO_THEME_COLOR.DARK_2: "#44546A",
                MSO_THEME_COLOR.LIGHT_1: "#FFFFFF",
                MSO_THEME_COLOR.LIGHT_2: "#E7E6E6",
            }
            return theme_map.get(cf.theme_color, "#CCCCCC")
    except Exception:
        pass
    return ""


def extract_fill(fill) -> Dict[str, Any]:
    """提取形状/背景填充。"""
    out: Dict[str, Any] = {"type": "none"}
    if fill is None:
        return out
    try:
        ft = fill.type
        if ft == MSO_FILL_TYPE.BACKGROUND or ft is None:
            return {"type": "inherit"}
        if ft == MSO_FILL_TYPE.SOLID:
            color = _color_from_format(fill.fore_color)
            if color:
                return {"type": "solid", "color": color}
        if ft == MSO_FILL_TYPE.GRADIENT:
            stops: List[Dict[str, str]] = []
            try:
                for stop in fill.gradient_stops:
                    stops.append({"color": _color_from_format(stop.color) or "#888888"})
            except Exception:
                pass
            if stops:
                return {"type": "gradient", "stops": stops}
        if ft == MSO_FILL_TYPE.PICTURE:
            return {"type": "picture", "image_path": ""}
        if ft == MSO_FILL_TYPE.PATTERNED:
            color = _color_from_format(fill.fore_color)
            return {"type": "solid", "color": color or "#DDDDDD"}
    except Exception:
        pass
    return out


def extract_line(line) -> Dict[str, Any]:
    out: Dict[str, Any] = {"width": 0, "color": ""}
    if line is None:
        return out
    try:
        out["width"] = _safe_int(getattr(line, "width", 0))
        out["color"] = _color_from_format(line.color)
    except Exception:
        pass
    return out


def shape_has_visual(fill_meta: Dict[str, Any], line_meta: Dict[str, Any], is_picture: bool) -> bool:
    if is_picture:
        return True
    ft = fill_meta.get("type")
    if ft == "solid" and fill_meta.get("color"):
        return True
    if ft == "gradient" and fill_meta.get("stops"):
        return True
    if ft == "picture" and fill_meta.get("image_path"):
        return True
    if line_meta.get("color") and int(line_meta.get("width") or 0) > 0:
        return True
    return False


def save_picture_blob(blob: bytes, ext: str, assets_dir: str, prefix: str) -> str:
    os.makedirs(assets_dir, exist_ok=True)
    ext_clean = (ext or "png").lstrip(".").lower()
    if ext_clean not in ("png", "jpg", "jpeg", "gif", "bmp", "webp", "emf", "wmf"):
        ext_clean = "png"
    name = f"{prefix}_{uuid4().hex[:8]}.{ext_clean}"
    path = os.path.join(assets_dir, name)
    with open(path, "wb") as f:
        f.write(blob)
    return path


def save_shape_image(shape, assets_dir: str, prefix: str) -> str:
    try:
        img = shape.image
        return save_picture_blob(img.blob, img.ext, assets_dir, prefix)
    except Exception:
        return ""


def _try_picture_fill_path(fill, slide_part, assets_dir: str, prefix: str) -> str:
    """尝试从 picture fill 提取背景图。"""
    try:
        blip = fill._xFill.find(".//{http://schemas.openxmlformats.org/drawingml/2006/main}blip")
        if blip is None:
            return ""
        r_embed = blip.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed")
        if not r_embed:
            return ""
        part = slide_part.related_part(r_embed)
        ext = os.path.splitext(part.partname)[1].lstrip(".") or "png"
        return save_picture_blob(part.blob, ext, assets_dir, prefix)
    except Exception:
        return ""


def extract_slide_background(slide, assets_dir: str, slide_idx: int) -> Dict[str, Any]:
    """从 slide / layout / master 链提取有效背景。"""
    sources: List[Any] = []
    try:
        sources.append(slide)
    except Exception:
        pass
    try:
        sources.append(slide.slide_layout)
    except Exception:
        pass
    try:
        sources.append(slide.slide_layout.slide_master)
    except Exception:
        pass

    slide_part = slide.part
    prefix = f"bg_s{slide_idx}"

    for src in sources:
        try:
            fill = src.background.fill
            meta = extract_fill(fill)
            if meta.get("type") == "inherit":
                continue
            if meta.get("type") == "picture":
                path = _try_picture_fill_path(fill, slide_part, assets_dir, prefix)
                if path:
                    meta["image_path"] = path
                    return meta
            if meta.get("type") in ("solid", "gradient") and (
                meta.get("color") or meta.get("stops")
            ):
                return meta
        except Exception:
            continue

    return {"type": "solid", "color": "#FFFFFF"}


def extract_text_style(shape) -> Dict[str, Any]:
    """从首段首 run 提取文本样式。"""
    style: Dict[str, Any] = {}
    try:
        if not getattr(shape, "has_text_frame", False):
            return style
        paras = shape.text_frame.paragraphs
        if not paras:
            return style
        para = paras[0]
        style["align"] = str(getattr(para, "alignment", "") or "")
        runs = para.runs
        if not runs:
            return style
        run = runs[0]
        font = run.font
        if font.size:
            style["font_size_pt"] = float(font.size.pt)
        if font.bold:
            style["bold"] = True
        if font.name:
            style["font_name"] = font.name
        color = _color_from_format(font.color)
        if color:
            style["color"] = color
    except Exception:
        pass
    return style


def shape_auto_name(shape) -> str:
    try:
        if shape.shape_type == MSO_SHAPE_TYPE.LINE:
            return "line"
        if shape.shape_type == MSO_SHAPE_TYPE.FREEFORM:
            return "freeform"
        if shape.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE:
            return str(getattr(shape, "auto_shape_type", "rect") or "rect")
    except Exception:
        pass
    return "rect"
