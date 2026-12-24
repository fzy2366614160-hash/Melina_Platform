"""Code Camp 业务逻辑：L0/L1/L2/L3 CRUD 与 quiz_bank。"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from app.code_camp.model import (
    ensure_workspace_shape,
    find_l1,
    find_l1_language,
    get_l2,
    get_l2_list,
    new_id,
    sample_workspace,
)
from app.repositories.json_repo import JsonRepository


class CodeCampService:
    def __init__(self, repo: JsonRepository) -> None:
        self._repo = repo

    def load(self) -> Dict[str, Any]:
        data = self._repo.load()
        shaped = ensure_workspace_shape(data)
        if shaped != data:
            self._repo.save(shaped)
        return shaped

    def save(self, data: Dict[str, Any]) -> Dict[str, Any]:
        return self._repo.save(ensure_workspace_shape(data))

    def list_languages(self) -> List[Dict[str, Any]]:
        ws = self.load()
        langs = ws.get("languages") if isinstance(ws.get("languages"), list) else []
        return sorted(
            [dict(x) for x in langs if isinstance(x, dict)],
            key=lambda x: int(x.get("order") or 0),
        )

    def create_language(
        self,
        *,
        lang_id: str,
        title: str,
        order: Optional[int] = None,
    ) -> Dict[str, Any]:
        ws = self.load()
        langs = list(ws.get("languages") or [])
        if any(
            isinstance(l, dict) and str(l.get("id") or "") == lang_id
            for l in langs
        ):
            raise ValueError(f"语言已存在: {lang_id}")
        pos = len(langs) if order is None else max(0, min(order, len(langs)))
        lang = {"id": lang_id, "title": (title.strip() or lang_id), "order": pos}
        langs.insert(pos, lang)
        for i, l in enumerate(langs):
            if isinstance(l, dict):
                l["order"] = i
        ws["languages"] = langs
        l1_blocks = ws.setdefault("l1_blocks", {})
        if not isinstance(l1_blocks, dict):
            l1_blocks = {}
            ws["l1_blocks"] = l1_blocks
        if lang_id not in l1_blocks:
            l1_blocks[lang_id] = []
        return self.save(ws)

    def knowledge_tree(self, language: str) -> List[Dict[str, Any]]:
        ws = self.load()
        blocks = ws.get("l1_blocks") if isinstance(ws.get("l1_blocks"), dict) else {}
        items = blocks.get(language)
        if not isinstance(items, list):
            return []
        return sorted(
            [dict(x) for x in items if isinstance(x, dict)],
            key=lambda x: int(x.get("order") or 0),
        )

    def get_doc(self, l1_id: str) -> Dict[str, Any]:
        ws = self.load()
        l1 = find_l1(ws, l1_id)
        if not l1:
            raise ValueError(f"未找到 L1 block: {l1_id}")
        lang = find_l1_language(ws, l1_id) or str(l1.get("language") or "")
        l2_list = get_l2_list(ws, l1_id)
        quizzes = [
            dict(q)
            for q in (ws.get("quiz_bank") or [])
            if isinstance(q, dict) and str(q.get("l1_id") or "") == l1_id
        ]
        quizzes.sort(key=lambda x: int(x.get("order") or 0))
        return {
            "l1": l1,
            "language": lang,
            "l2_blocks": l2_list,
            "quiz_bank": quizzes,
        }

    def move_l1(
        self,
        *,
        block_id: str,
        language: str,
        new_order: int,
        target_language: Optional[str] = None,
    ) -> Dict[str, Any]:
        ws = self.load()
        l1_blocks = ws.setdefault("l1_blocks", {})
        if not isinstance(l1_blocks, dict):
            l1_blocks = {}
            ws["l1_blocks"] = l1_blocks
        src_lang = language
        dst_lang = target_language or language
        src_list = list(l1_blocks.get(src_lang) or [])
        if not isinstance(l1_blocks.get(dst_lang), list):
            l1_blocks[dst_lang] = []

        moving: Optional[Dict[str, Any]] = None
        new_src: List[Dict[str, Any]] = []
        for b in src_list:
            if not isinstance(b, dict):
                continue
            if str(b.get("block_id") or "") == block_id:
                moving = dict(b)
            else:
                new_src.append(b)
        if not moving:
            raise ValueError(f"未找到 L1: {block_id}")

        if dst_lang != src_lang:
            l1_blocks[src_lang] = new_src
            moving["language"] = dst_lang
            dst_list = list(l1_blocks.get(dst_lang) or [])
        else:
            dst_list = new_src

        dst_list = [b for b in dst_list if str(b.get("block_id") or "") != block_id]
        order = max(0, min(new_order, len(dst_list)))
        dst_list.insert(order, moving)
        for i, b in enumerate(dst_list):
            b["order"] = i
        l1_blocks[dst_lang] = dst_list
        return self.save(ws)

    def create_l1(self, *, language: str, title: str, order: Optional[int] = None) -> Dict[str, Any]:
        ws = self.load()
        l1_blocks = ws.setdefault("l1_blocks", {})
        if not isinstance(l1_blocks, dict):
            l1_blocks = {}
            ws["l1_blocks"] = l1_blocks
        items = list(l1_blocks.get(language) or [])
        bid = new_id("l1")
        pos = len(items) if order is None else max(0, min(order, len(items)))
        block = {
            "block_id": bid,
            "title": title.strip() or "未命名",
            "language": language,
            "order": pos,
            "collapsed": False,
        }
        items.insert(pos, block)
        for i, b in enumerate(items):
            b["order"] = i
        l1_blocks[language] = items
        ws.setdefault("l2_blocks", {})[bid] = []
        return self.save(ws)

    def create_l2(self, *, parent_l1: str, title: str, order: Optional[int] = None) -> Dict[str, Any]:
        ws = self.load()
        if not find_l1(ws, parent_l1):
            raise ValueError(f"未找到 L1: {parent_l1}")
        l2_map = ws.setdefault("l2_blocks", {})
        if not isinstance(l2_map, dict):
            l2_map = {}
            ws["l2_blocks"] = l2_map
        items = list(l2_map.get(parent_l1) or [])
        sid = new_id("l2")
        pos = len(items) if order is None else max(0, min(order, len(items)))
        block = {
            "sub_block_id": sid,
            "parent_l1": parent_l1,
            "title": title.strip() or "未命名",
            "order": pos,
            "content_blocks": [
                {"type": "text", "content": ""},
            ],
        }
        items.insert(pos, block)
        for i, b in enumerate(items):
            b["order"] = i
        l2_map[parent_l1] = items
        return self.save(ws)

    def update_block(
        self,
        *,
        l1_id: str,
        l2_id: str,
        block_index: int,
        block: Dict[str, Any],
    ) -> Dict[str, Any]:
        ws = self.load()
        l2 = get_l2(ws, l1_id, l2_id)
        if not l2:
            raise ValueError("未找到 L2 block")
        blocks = list(l2.get("content_blocks") or [])
        if block_index < 0 or block_index >= len(blocks):
            raise ValueError("block_index 越界")
        blocks[block_index] = dict(block)
        l2["content_blocks"] = blocks
        self._write_l2(ws, l1_id, l2_id, l2)
        return self.save(ws)

    def append_block(
        self,
        *,
        l1_id: str,
        l2_id: str,
        block: Dict[str, Any],
        index: Optional[int] = None,
    ) -> Dict[str, Any]:
        ws = self.load()
        l2 = get_l2(ws, l1_id, l2_id)
        if not l2:
            raise ValueError("未找到 L2 block")
        blocks = list(l2.get("content_blocks") or [])
        pos = len(blocks) if index is None else max(0, min(index, len(blocks)))
        blocks.insert(pos, dict(block))
        l2["content_blocks"] = blocks
        self._write_l2(ws, l1_id, l2_id, l2)
        return self.save(ws)

    def update_l1(self, *, block_id: str, title: str) -> Dict[str, Any]:
        ws = self.load()
        l1 = find_l1(ws, block_id)
        if not l1:
            raise ValueError(f"未找到 L1: {block_id}")
        l1["title"] = title.strip() or "未命名"
        return self.save(ws)

    def delete_l1(self, *, block_id: str, language: Optional[str] = None) -> Dict[str, Any]:
        ws = self.load()
        l1_blocks = ws.setdefault("l1_blocks", {})
        if not isinstance(l1_blocks, dict):
            raise ValueError(f"未找到 L1: {block_id}")
        lang = language or find_l1_language(ws, block_id)
        if not lang:
            raise ValueError(f"未找到 L1: {block_id}")
        items = [b for b in (l1_blocks.get(lang) or []) if isinstance(b, dict)]
        new_items = [b for b in items if str(b.get("block_id") or "") != block_id]
        if len(new_items) == len(items):
            raise ValueError(f"未找到 L1: {block_id}")
        for i, b in enumerate(new_items):
            b["order"] = i
        l1_blocks[lang] = new_items
        l2_map = ws.setdefault("l2_blocks", {})
        if isinstance(l2_map, dict):
            l2_map.pop(block_id, None)
        bank = [
            q
            for q in (ws.get("quiz_bank") or [])
            if not (isinstance(q, dict) and str(q.get("l1_id") or "") == block_id)
        ]
        ws["quiz_bank"] = bank
        return self.save(ws)

    def update_l2(self, *, parent_l1: str, sub_block_id: str, title: str) -> Dict[str, Any]:
        ws = self.load()
        l2 = get_l2(ws, parent_l1, sub_block_id)
        if not l2:
            raise ValueError("未找到 L2 block")
        l2["title"] = title.strip() or "未命名"
        self._write_l2(ws, parent_l1, sub_block_id, l2)
        return self.save(ws)

    def move_l2(self, *, parent_l1: str, sub_block_id: str, new_order: int) -> Dict[str, Any]:
        ws = self.load()
        l2_map = ws.setdefault("l2_blocks", {})
        items = [b for b in (l2_map.get(parent_l1) or []) if isinstance(b, dict)]
        moving: Optional[Dict[str, Any]] = None
        rest: List[Dict[str, Any]] = []
        for b in items:
            if str(b.get("sub_block_id") or "") == sub_block_id:
                moving = dict(b)
            else:
                rest.append(b)
        if not moving:
            raise ValueError("未找到 L2 block")
        order = max(0, min(new_order, len(rest)))
        rest.insert(order, moving)
        for i, b in enumerate(rest):
            b["order"] = i
        l2_map[parent_l1] = rest
        return self.save(ws)

    def delete_l2(self, *, parent_l1: str, sub_block_id: str) -> Dict[str, Any]:
        ws = self.load()
        l2_map = ws.setdefault("l2_blocks", {})
        items = [b for b in (l2_map.get(parent_l1) or []) if isinstance(b, dict)]
        new_items = [b for b in items if str(b.get("sub_block_id") or "") != sub_block_id]
        if len(new_items) == len(items):
            raise ValueError("未找到 L2 block")
        for i, b in enumerate(new_items):
            b["order"] = i
        l2_map[parent_l1] = new_items
        return self.save(ws)

    def delete_block(self, *, l1_id: str, l2_id: str, block_index: int) -> Dict[str, Any]:
        ws = self.load()
        l2 = get_l2(ws, l1_id, l2_id)
        if not l2:
            raise ValueError("未找到 L2 block")
        blocks = list(l2.get("content_blocks") or [])
        if block_index < 0 or block_index >= len(blocks):
            raise ValueError("block_index 越界")
        blocks.pop(block_index)
        l2["content_blocks"] = blocks
        self._write_l2(ws, l1_id, l2_id, l2)
        return self.save(ws)

    def language_outline(self, language: str = "") -> Dict[str, Any]:
        ws = self.load()
        want = str(language or "").strip()
        rows: List[Dict[str, Any]] = []
        for lang in self.list_languages():
            lid = str(lang.get("id") or "")
            if want and lid != want:
                continue
            chapters: List[Dict[str, Any]] = []
            for block in self.knowledge_tree(lid):
                bid = str(block.get("block_id") or "")
                sections = [str(item.get("title") or "") for item in get_l2_list(ws, bid)]
                chapters.append({"id": bid, "title": str(block.get("title") or ""), "sections": sections})
            rows.append({"id": lid, "title": str(lang.get("title") or lid), "chapters": chapters})
        return {"languages": rows}

    def write_chapter(
        self,
        *,
        language: str,
        title: str,
        sections: List[Dict[str, Any]],
        quizzes: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """写入一篇语言知识块。同名篇章不覆盖，只补还没有的小节。"""
        lang = str(language or "").strip().lower()
        chapter = str(title or "").strip()
        if not _LANG_ID.match(lang):
            raise ValueError("语言标识要用小写英文，例如 python、java")
        if not chapter or len(chapter) > 40:
            raise ValueError("篇章标题要在 1 到 40 字")
        clean_sections = [_clean_section(item, i) for i, item in enumerate(sections or [], start=1)]
        _reject_repeated_code(clean_sections)
        if not 3 <= len(clean_sections) <= 12:
            raise ValueError("一篇知识块要有 3 到 12 个小节")
        clean_quizzes = [_clean_quiz(item, i) for i, item in enumerate(quizzes or [], start=1)]
        if not 4 <= len(clean_quizzes) <= 12:
            raise ValueError("一篇知识块要配 4 到 12 道题")
        hands_on = [item for item in clean_quizzes if item["quiz_type"] in ("write", "fill_code", "debug")]
        if len(hands_on) < 2:
            raise ValueError("一篇里至少 2 道能改代码的题（write、fill_code 或 debug）。不要整篇都是看输出。")
        if not any(item["quiz_type"] == "write" for item in clean_quizzes):
            raise ValueError("一篇里至少 1 道 write：题干让学生写一段小程序，code_snippet 只留骨架，不要给答案。")
        ws = self.load()
        self._ensure_language(ws, lang)
        l1 = _find_l1_by_title(ws, lang, chapter)
        created_chapter = l1 is None
        if l1 is None:
            bid = new_id("l1")
            items = list((ws.get("l1_blocks") or {}).get(lang) or [])
            items.append(
                {
                    "block_id": bid,
                    "title": chapter,
                    "language": lang,
                    "order": len(items),
                    "collapsed": False,
                }
            )
            ws.setdefault("l1_blocks", {})[lang] = items
            ws.setdefault("l2_blocks", {})[bid] = []
            l1_id = bid
        else:
            l1_id = str(l1.get("block_id") or "")
        existing = {str(item.get("title") or "") for item in get_l2_list(ws, l1_id)}
        added: List[str] = []
        skipped: List[str] = []
        l2_items = list((ws.get("l2_blocks") or {}).get(l1_id) or [])
        for section in clean_sections:
            if section["title"] in existing:
                skipped.append(section["title"])
                continue
            sid = new_id("l2")
            l2_items.append(
                {
                    "sub_block_id": sid,
                    "parent_l1": l1_id,
                    "title": section["title"],
                    "order": len(l2_items),
                    "content_blocks": [
                        {"type": "text", "content": section["explanation"]},
                        {"type": "code", "language": lang, "content": section["code"]},
                    ],
                }
            )
            existing.add(section["title"])
            added.append(section["title"])
        for i, item in enumerate(l2_items):
            if isinstance(item, dict):
                item["order"] = i
        ws.setdefault("l2_blocks", {})[l1_id] = l2_items
        ws["agent_cursor"] = {"track": "language", "language": lang, "l1_id": l1_id, "title": chapter}
        self.save(ws)
        quiz_count = 0
        if created_chapter or added:
            _ws, created_quizzes = self.append_quizzes(l1_id, clean_quizzes)
            quiz_count = len(created_quizzes)
        return {
            "ok": True,
            "language": lang,
            "l1_id": l1_id,
            "title": chapter,
            "created_chapter": created_chapter,
            "added_sections": added,
            "skipped_sections": skipped,
            "quizzes": quiz_count,
        }

    def write_chapters(self, *, language: str, chapters: List[Dict[str, Any]]) -> Dict[str, Any]:
        """一次写入多个知识篇章。某一篇校验失败时，前面已经写上的保留。"""
        batch = [item for item in (chapters or []) if isinstance(item, dict)]
        if not batch:
            raise ValueError("至少要写一个知识篇章")
        if len(batch) > 2:
            raise ValueError("一次最多写 2 个知识篇章。写完再调用，把剩下的补上。")
        written: List[Dict[str, Any]] = []
        for index, chapter in enumerate(batch, start=1):
            try:
                written.append(
                    self.write_chapter(
                        language=language,
                        title=str(chapter.get("title") or ""),
                        sections=chapter.get("sections") if isinstance(chapter.get("sections"), list) else [],
                        quizzes=chapter.get("quizzes") if isinstance(chapter.get("quizzes"), list) else [],
                    )
                )
            except ValueError as exc:
                return {
                    "ok": False,
                    "error": f"第 {index} 个知识篇章没写上：{exc}",
                    "written": written,
                }
        return {"ok": True, "language": str(language or "").strip().lower(), "written": written, "count": len(written)}

    def append_quizzes(self, l1_id: str, items: List[Dict[str, Any]]) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
        """新题插入 quiz_bank 头部，不删旧题。"""
        ws = self.load()
        bank = list(ws.get("quiz_bank") or [])
        existing_for_l1 = [q for q in bank if isinstance(q, dict) and str(q.get("l1_id") or "") == l1_id]
        max_order = max([int(q.get("order") or 0) for q in existing_for_l1], default=0)
        created: List[Dict[str, Any]] = []
        for i, item in enumerate(items):
            q = {
                "quiz_id": new_id("q"),
                "l1_id": l1_id,
                "created_at": item.get("created_at") or _ts(),
                "order": max_order + len(items) - i,
                "quiz_type": str(item.get("quiz_type") or "theory"),
                "question": str(item.get("question") or ""),
                "code_snippet": str(item.get("code_snippet") or ""),
                "answer": item.get("answer"),
            }
            created.append(q)
        ws["quiz_bank"] = created + bank
        self.save(ws)
        return ws, created

    def _ensure_language(self, ws: Dict[str, Any], lang: str) -> None:
        langs = [item for item in (ws.get("languages") or []) if isinstance(item, dict)]
        titles = {"python": "Python", "java": "Java", "javascript": "JavaScript", "cpp": "C++"}
        if not any(str(item.get("id") or "") == lang for item in langs):
            langs.append({"id": lang, "title": titles.get(lang, lang), "order": len(langs)})
            for i, item in enumerate(langs):
                item["order"] = i
            ws["languages"] = langs
        blocks = ws.setdefault("l1_blocks", {})
        if not isinstance(blocks, dict):
            blocks = {}
            ws["l1_blocks"] = blocks
        if lang not in blocks:
            blocks[lang] = []

    def _write_l2(self, ws: Dict[str, Any], l1_id: str, l2_id: str, l2: Dict[str, Any]) -> None:
        l2_map = ws.setdefault("l2_blocks", {})
        items = list(l2_map.get(l1_id) or [])
        for i, b in enumerate(items):
            if str(b.get("sub_block_id") or "") == l2_id:
                items[i] = l2
                break
        l2_map[l1_id] = items


_LANG_ID = re.compile(r"^[a-z][a-z0-9_]{0,20}$")
_QUIZ_TYPES = {"theory", "fill_code", "debug", "output_predict", "write"}


def _ensure_text(value: Any, label: str, minimum: int, maximum: int) -> str:
    text = str(value or "").strip()
    if len(text) < minimum or len(text) > maximum:
        raise ValueError(f"{label}长度要在 {minimum} 到 {maximum} 字")
    return text


def _clean_section(raw: Any, index: int) -> Dict[str, str]:
    if not isinstance(raw, dict):
        raise ValueError(f"第 {index} 节不是对象")
    title = _ensure_text(raw.get("title"), f"第 {index} 节标题", 1, 40)
    explanation = _ensure_text(raw.get("explanation"), f"第 {index} 节说明", 180, 1600)
    if any(mark in explanation for mark in ("修改原对象", "抛异常：", "返回值：无", "返回值：有")):
        raise ValueError(
            f"第 {index} 节不要写成方法卡片。"
            "说明要讲这个词是什么、写在文件的哪一行、为什么需要它。"
            "只有某一节真的在讲一个方法时，才用普通句子说它改不改原数据。"
        )
    code = _ensure_text(raw.get("code"), f"第 {index} 节代码", 8, 2000)
    return {"title": title, "explanation": explanation, "code": code}


def _clean_quiz(raw: Any, index: int) -> Dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError(f"第 {index} 题不是对象")
    quiz_type = str(raw.get("quiz_type") or "").strip()
    if quiz_type not in _QUIZ_TYPES:
        raise ValueError(f"第 {index} 题题型要是 theory、write、fill_code、debug、output_predict")
    question = _ensure_text(raw.get("question"), f"第 {index} 题题干", 8, 400)
    snippet = str(raw.get("code_snippet") or "").strip()
    if quiz_type in ("write", "fill_code", "debug", "output_predict") and len(snippet) < 4:
        raise ValueError(f"第 {index} 题要带代码片段")
    if quiz_type in ("write", "fill_code", "debug") and not any(mark in snippet for mark in ("{", "(", "\n")):
        raise ValueError(f"第 {index} 题要把真正的代码放进 code_snippet，不能只写「代码骨架」")
    return {
        "quiz_type": quiz_type,
        "question": question,
        "code_snippet": snippet[:1200],
        "answer": None,
    }


def _reject_repeated_code(sections: List[Dict[str, str]]) -> None:
    seen: Dict[str, str] = {}
    for section in sections:
        key = " ".join(section["code"].split())
        previous = seen.get(key)
        if previous:
            raise ValueError(f"「{section['title']}」和「{previous}」用了同一段代码，每个知识块要有自己的例子")
        seen[key] = section["title"]


def _find_l1_by_title(ws: Dict[str, Any], language: str, title: str) -> Optional[Dict[str, Any]]:
    for block in (ws.get("l1_blocks") or {}).get(language) or []:
        if isinstance(block, dict) and str(block.get("title") or "").strip() == title:
            return block
    return None


def open_code_camp_service() -> CodeCampService:
    """工具和测试用。CODE_CAMP_WORKSPACE 指向临时文件时不碰正式工作区。"""
    import os

    from app.code_camp.model import sample_workspace
    from app.data_layout import DataLayout

    env = os.environ.get("CODE_CAMP_WORKSPACE", "").strip()
    path = env or str(DataLayout().app_path("code_camp", "workspace.json"))
    return CodeCampService(JsonRepository(path, default_data=sample_workspace()))


def _ts() -> int:
    import time

    return int(time.time())
