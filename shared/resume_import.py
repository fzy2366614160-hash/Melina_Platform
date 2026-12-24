"""从 Word、文本、网页里抽出正文，并把模型总结写进档案。

只追加。已经写在档案里的句子不会被这次总结覆盖。
"""

from __future__ import annotations

import json
import os
import re
import zipfile
from typing import Any, Dict
from xml.etree import ElementTree

import personal_store

_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_TEXT_EXT = {".txt", ".md", ".markdown", ".csv", ".html", ".htm", ".rtf"}
_MAX_CHARS = 12000


def extract_text(path: str) -> Dict[str, Any]:
    raw = str(path or "")
    if not raw or not os.path.isfile(raw):
        return {"ok": False, "error": "找不到这个文件"}
    ext = os.path.splitext(raw)[1].lower()
    try:
        if ext == ".docx":
            text = _docx_text(raw)
        elif ext == ".pdf":
            text = _pdf_text(raw)
        elif ext in _TEXT_EXT:
            text = _plain_text(raw, ext)
        elif ext == ".doc":
            return {"ok": False, "error": "旧版 .doc 请另存为 .docx 再导入"}
        else:
            return {"ok": False, "error": "支持 Word、PDF、txt、Markdown、网页"}
    except Exception as exc:  # noqa: BLE001 — 把读文件失败交回界面
        return {"ok": False, "error": str(exc) or "没有读出文字"}
    text = text.strip()
    if not text:
        return {"ok": False, "error": "文件里没有可提取的文字"}
    clipped = text[:_MAX_CHARS]
    return {
        "ok": True,
        "text": clipped,
        "clipped": len(text) > _MAX_CHARS,
        "filename": os.path.basename(raw),
    }


def parse_summary(raw: str) -> Dict[str, Any]:
    body = str(raw or "").strip()
    start, end = body.find("{"), body.rfind("}")
    if start < 0 or end <= start:
        return {"ok": False, "error": "模型没有返回可解析的总结"}
    try:
        data = json.loads(body[start : end + 1])
    except json.JSONDecodeError:
        return {"ok": False, "error": "模型返回的总结不是 JSON"}
    if not isinstance(data, dict):
        return {"ok": False, "error": "模型返回的总结格式不对"}
    summary = {key: str(data.get(key) or "").strip() for key in personal_store.SECTIONS}
    summary["impression"] = str(data.get("impression") or "").strip()
    if not any(summary.values()):
        return {"ok": False, "error": "模型没有总结出可写入的内容"}
    return {"ok": True, "summary": summary}


def apply_summary(data: Dict[str, Any], summary: Dict[str, Any]) -> Dict[str, Any]:
    """把总结追加进档案。已有印象不为空时不改印象。"""
    added = []
    for key in personal_store.SECTIONS:
        text = str((summary or {}).get(key) or "").strip()
        if not text:
            continue
        result = personal_store.set_section(data, key, text, mode="append")
        if result.get("changed"):
            added.append(personal_store.SECTIONS[key])
    impression = str((summary or {}).get("impression") or "").strip()
    current = str((data.get("profile") or {}).get("impression") or "").strip()
    if impression and not current:
        personal_store.set_impression(data, impression, source="ai")
        added.append("总体印象")
    return {"ok": True, "added": added}


def _docx_text(path: str) -> str:
    with zipfile.ZipFile(path) as package:
        xml = package.read("word/document.xml")
    root = ElementTree.fromstring(xml)
    lines = []
    for para in root.iter(_W_NS + "p"):
        parts = [node.text or "" for node in para.iter(_W_NS + "t")]
        line = "".join(parts).strip()
        if line:
            lines.append(line)
    return "\n".join(lines)


def _plain_text(path: str, ext: str) -> str:
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        raw = fh.read()
    if ext in {".html", ".htm"}:
        raw = re.sub(r"(?is)<script.*?>.*?</script>", " ", raw)
        raw = re.sub(r"(?is)<style.*?>.*?</style>", " ", raw)
        raw = re.sub(r"(?s)<[^>]+>", " ", raw)
    elif ext == ".rtf":
        raw = re.sub(r"\\'[0-9a-fA-F]{2}", " ", raw)
        raw = re.sub(r"\\[a-zA-Z]+-?\d* ?", "", raw)
        raw = raw.replace("{", " ").replace("}", " ")
    return re.sub(r"[ \t]+\n", "\n", raw)


def _pdf_text(path: str) -> str:
    reader = _pdf_reader()
    if reader is None:
        raise RuntimeError("未安装 PDF 读取库，请改用 Word 或 txt")
    doc = reader(path)
    pages = []
    for page in getattr(doc, "pages", []):
        pages.append(page.extract_text() or "")
    return "\n".join(pages)


def _pdf_reader():
    try:
        from pypdf import PdfReader

        return PdfReader
    except ImportError:
        pass
    try:
        from PyPDF2 import PdfReader

        return PdfReader
    except ImportError:
        return None
