# -*- coding: utf-8 -*-
"""把结构化条目写进系统已有的新增入口。

口语写入英语学习 workspace 的 speaking.collections，题目形状与界面「新增题目」一致。
阅读和听力写入本地书架 Library.add_local_book，阅读器可以打开，听力模式也能朗读。
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from typing import Any

from app.data_layout import DataLayout

_TOP = "演示·口语"


def _sid(prefix: str, text: str) -> str:
    digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:10]
    return f"{prefix}_demo_{digest}"


def ingest_speaking(exam: str, topics: list[dict[str, Any]]) -> dict[str, Any]:
    path = DataLayout().app_path("english_learning", "workspace.json")
    with open(path, "r", encoding="utf-8") as handle:
        workspace = json.load(handle)
    if not isinstance(workspace, dict):
        raise ValueError("英语学习数据不是对象")
    speaking = workspace.get("speaking")
    if not isinstance(speaking, dict):
        speaking = {"home": {"title": "口语", "blocks": []}, "collections": [], "exams": []}
        workspace["speaking"] = speaking
    columns = speaking.setdefault("collections", [])
    top = next(
        (node for node in columns if isinstance(node, dict) and node.get("title") == _TOP),
        None,
    )
    if top is None:
        top = {
            "id": "sp_demo_bank",
            "title": _TOP,
            "body": "",
            "blocks": [],
            "children": [],
            "source": "smart_crawler_demo",
        }
        columns.append(top)
    children = top.setdefault("children", [])
    added_topics = 0
    added_questions = 0
    for topic in topics:
        title = f"【演示·{exam}】{topic.get('title') or '未命名'}"
        child = next(
            (node for node in children if isinstance(node, dict) and node.get("title") == title),
            None,
        )
        if child is None:
            child = {
                "id": _sid("sc", title),
                "title": title,
                "body": "",
                "blocks": [],
                "children": None,
                "questions": [],
                "heat": "keep",
                "source": "smart_crawler_demo",
                "exam": exam,
            }
            children.append(child)
            added_topics += 1
        questions = child.setdefault("questions", [])
        have = {str(item.get("text") or "").strip() for item in questions if isinstance(item, dict)}
        for question in topic.get("questions") or []:
            text = str(question.get("text") or "").strip()
            if not text or text in have:
                continue
            questions.append({
                "id": _sid("sq", text),
                "text": text,
                "part": str(question.get("part") or ""),
                "hints": [str(hint) for hint in (question.get("hints") or []) if str(hint).strip()],
            })
            have.add(text)
            added_questions += 1
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(workspace, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return {
        "tool": "speaking.collections.questions",
        "path": path,
        "top": _TOP,
        "added_topics": added_topics,
        "added_questions": added_questions,
    }


def ingest_book(exam: str, kind: str, title: str, text: str) -> dict[str, Any]:
    library_cls, chapter_cls = _load_library()
    library = library_cls()
    stored = f"【演示·{exam}】{title}"
    for record in library.list_local_books():
        if str(record.get("title") or "") == stored:
            return {
                "tool": "Library.add_local_book",
                "path": str(library._path),
                "book_id": record.get("book_id") or "",
                "title": stored,
                "added": False,
                "kind": kind,
            }
    book_id = library.add_local_book(
        stored,
        [chapter_cls(title=title, content=text)],
        source_path="smart_crawler_demo",
    )
    return {
        "tool": "Library.add_local_book",
        "path": str(library._path),
        "book_id": book_id,
        "title": stored,
        "added": True,
        "kind": kind,
    }


def ingest_code_outline(
    language: str,
    l1_title: str,
    topics: list[str],
    sample: dict[str, str] | None = None,
    sample_title: str = "",
) -> dict[str, Any]:
    """代码训练营：一级是课程，二级是知识点。示例代码只挂在第一个知识点上。"""
    from app.code_camp.model import get_l2_list, sample_workspace
    from app.code_camp.service import CodeCampService
    from app.repositories.json_repo import JsonRepository

    path = DataLayout().app_path("code_camp", "workspace.json")
    service = CodeCampService(JsonRepository(path, default_data=sample_workspace()))
    workspace = service.load()
    langs = workspace.get("languages") if isinstance(workspace.get("languages"), list) else []
    if not any(isinstance(item, dict) and item.get("id") == language for item in langs):
        workspace = service.create_language(lang_id=language, title=language)
    blocks = (workspace.get("l1_blocks") or {}).get(language) or []
    existing = next(
        (block for block in blocks if isinstance(block, dict) and block.get("title") == l1_title),
        None,
    )
    if existing:
        return {
            "tool": "CodeCampService.create_l1",
            "path": path,
            "added": False,
            "l1": existing.get("block_id") or "",
            "topics": len(topics),
        }
    workspace = service.create_l1(language=language, title=l1_title)
    blocks = (workspace.get("l1_blocks") or {}).get(language) or []
    created = next(block for block in blocks if isinstance(block, dict) and block.get("title") == l1_title)
    l1_id = str(created.get("block_id") or "")
    l2_ids: dict[str, str] = {}
    for title in topics:
        workspace = service.create_l2(parent_l1=l1_id, title=title)
        rows = get_l2_list(workspace, l1_id)
        hit = next((row for row in rows if row.get("title") == title), None)
        l2_ids[title] = str((hit or {}).get("sub_block_id") or "")
    first_l2 = l2_ids.get(sample_title) or next(iter(l2_ids.values()), "")
    if sample and first_l2:
        if sample.get("explain") or sample.get("exercise"):
            text = "\n".join(
                part for part in (
                    str(sample.get("explain") or ""),
                    ("练习：" + sample["exercise"]) if sample.get("exercise") else "",
                ) if part
            )
            workspace = service.append_block(
                l1_id=l1_id,
                l2_id=first_l2,
                block={"type": "text", "content": text},
            )
        if sample.get("code"):
            service.append_block(
                l1_id=l1_id,
                l2_id=first_l2,
                block={"type": "code", "language": language, "content": sample["code"]},
            )
    return {
        "tool": "CodeCampService.create_l1",
        "path": path,
        "added": True,
        "l1": l1_id,
        "topics": len(topics),
        "sample_page": bool(sample),
    }


def ingest_cards(folder_title: str, cards: list[dict[str, str]]) -> dict[str, Any]:
    """知识库全局卡片。不挂在某一篇长文下面，标题相同则不重复加。"""
    path = DataLayout().app_path("knowledge", "tree.json")
    with open(path, "r", encoding="utf-8") as handle:
        tree = json.load(handle)
    roots = tree.setdefault("roots", [])
    root = next((node for node in roots if isinstance(node, dict) and node.get("id") == "root_default"), None)
    if root is None:
        root = {"id": "root_default", "type": "node", "title": "知识库", "children": []}
        roots.append(root)
    children = root.setdefault("children", [])
    folder = next(
        (node for node in children if isinstance(node, dict) and node.get("title") == folder_title),
        None,
    )
    if folder is None:
        folder = {
            "id": _sid("node", folder_title),
            "type": "node",
            "title": folder_title,
            "children": [],
        }
        children.append(folder)
    added = 0
    have = {str(node.get("title") or "") for node in folder.get("children") or [] if isinstance(node, dict)}
    for card in cards:
        title = str(card.get("title") or "").strip()
        if not title or title in have:
            continue
        folder.setdefault("children", []).append({
            "id": _sid("card", title),
            "type": "card",
            "title": title,
            "content": str(card.get("content") or ""),
            "children": [],
        })
        have.add(title)
        added += 1
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(tree, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return {
        "tool": "knowledge.card",
        "path": path,
        "folder": folder_title,
        "added": added,
    }


def ingest_manuscript(title: str, body: str) -> dict[str, Any]:
    """文稿夹里新增一篇提纲，不改已有文稿的正文。"""
    path = DataLayout().app_path("notebook", "workspace.json")
    with open(path, "r", encoding="utf-8") as handle:
        workspace = json.load(handle)
    roots = workspace.get("roots") if isinstance(workspace.get("roots"), list) else []
    folder = next((node for node in roots if isinstance(node, dict) and node.get("id") == "nb_wengao"), None)
    if folder is None:
        raise ValueError("文稿夹不存在")
    files = folder.setdefault("children", [])
    if any(isinstance(node, dict) and node.get("title") == title for node in files):
        return {"tool": "notebook.file", "path": path, "title": title, "added": False}
    files.append({
        "id": _sid("nbf", title),
        "title": title,
        "node_type": "file",
        "content": body,
        "children": [],
    })
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(workspace, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    return {"tool": "notebook.file", "path": path, "title": title, "added": True}


def _load_library() -> tuple[Any, Any]:
    try:
        from reading_engine.novel.library import Library
        from reading_engine.novel.models import LocalChapter
        return Library, LocalChapter
    except ImportError:
        root = os.path.abspath(os.path.join(
            os.path.dirname(__file__), "..", "..", "..", "..", "..", "English_Component",
        ))
        if not os.path.isdir(os.path.join(root, "reading_engine")):
            raise
        if root not in sys.path:
            sys.path.insert(0, root)
        from reading_engine.novel.library import Library
        from reading_engine.novel.models import LocalChapter
        return Library, LocalChapter
