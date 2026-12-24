"""PPT Designer Agent — 文本结构规划 / 分页 / Layout 选择。"""

from __future__ import annotations

import re
from typing import Dict, List

from app.ppt_studio.model import SlidePlanItemModel, SlidePlanModel


class PptDesignerAgent:
    """Phase 2 规则型 Designer；后续可接 LLM。"""

    _LAYOUT_MAP = {
        "cover": "builtin_cover",
        "toc": "builtin_toc",
        "content": "builtin_content",
        "image_text": "builtin_image_text",
        "chart": "builtin_content",
        "ending": "builtin_ending",
        "unknown": "builtin_content",
    }

    def plan_from_text(self, text: str, *, title: str = "") -> SlidePlanModel:
        raw = str(text or "").strip()
        doc_title = str(title or "").strip() or self._extract_title(raw)
        sections = self._split_sections(raw)
        items: List[SlidePlanItemModel] = []

        items.append(
            SlidePlanItemModel(
                slide_type="cover",
                title=doc_title,
                body="AI 辅助演示文稿",
                layout_id=self._LAYOUT_MAP["cover"],
            )
        )

        if len(sections) > 1:
            toc_body = "\n".join(f"• {s['title']}" for s in sections)
            items.append(
                SlidePlanItemModel(
                    slide_type="toc",
                    title="目录",
                    body=toc_body,
                    layout_id=self._LAYOUT_MAP["toc"],
                )
            )

        for sec in sections:
            chunks = self._chunk_body(sec.get("body", ""))
            if not chunks:
                chunks = [sec.get("body", "")]
            for i, chunk in enumerate(chunks):
                st = "image_text" if i == 0 and len(chunks) == 1 and len(chunk) < 200 else "content"
                items.append(
                    SlidePlanItemModel(
                        slide_type=st,  # type: ignore[arg-type]
                        title=sec["title"] if i == 0 else f"{sec['title']}（续）",
                        body=chunk,
                        layout_id=self._LAYOUT_MAP[st],
                    )
                )

        items.append(
            SlidePlanItemModel(
                slide_type="ending",
                title="谢谢",
                body="Q & A",
                layout_id=self._LAYOUT_MAP["ending"],
            )
        )
        return SlidePlanModel(outline_title=doc_title, items=items)

    def _extract_title(self, text: str) -> str:
        lines = [x.strip() for x in text.split("\n") if x.strip()]
        if not lines:
            return "演示文稿"
        first = lines[0]
        return first if len(first) <= 40 else first[:40] + "…"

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

        return sections or [{"title": self._extract_title(text), "body": text}]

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
