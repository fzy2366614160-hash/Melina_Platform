"""收藏 / 取消收藏 — 统一入口（语义见 docs/remediation/FAVORITES.md）。

单词取消收藏 = 从 words[] 删除词条（不是 fav=False）。
例句取消星标 ≠ 删除 sentences_v2。
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from app.apps.english_learning import model as elm


def unfavorite_word_entry(ws: Dict[str, Any], word: Dict[str, Any]) -> None:
    """取消单词收藏：从 words[] 移除；保留 dict 副本供 UI 回显未收藏态。"""
    words = ws.get("words") or []
    if not isinstance(words, list):
        return
    ws["words"] = [x for x in words if x is not word]
    word["favorited"] = False
    word["fav_type"] = ""
    word["fav_source"] = ""


def unfavorite_word_by_id(ws: Dict[str, Any], word_id: str) -> Optional[Dict[str, Any]]:
    w = elm.find_word(ws.get("words") or [], word_id)
    if w is None:
        return None
    unfavorite_word_entry(ws, w)
    return w


def unfavorite_word_by_lemma(ws: Dict[str, Any], lemma: str) -> Optional[Dict[str, Any]]:
    w = elm.find_word_by_lemma(ws.get("words") or [], lemma)
    if w is None:
        return None
    unfavorite_word_entry(ws, w)
    return w


def apply_word_favorite(
    ws: Dict[str, Any],
    word: Dict[str, Any],
    *,
    fav_type: str,
    fav_source: str = "search",
    consider: bool = True,
) -> Dict[str, Any]:
    """标记已存在于 words[] 的词条为收藏（黄/红）。"""
    ft = fav_type if fav_type in ("yellow", "red") else "yellow"
    word["favorited"] = True
    word["fav_type"] = ft
    word["fav_source"] = fav_source or word.get("fav_source") or "search"
    if consider:
        elm.set_consider(word, True)
    return word


def add_word_favorite(
    ws: Dict[str, Any],
    word_shell: Dict[str, Any],
    *,
    fav_type: str = "yellow",
    fav_source: str = "search",
) -> Dict[str, Any]:
    """新词入库并收藏；若 lemma 已存在则更新收藏类型。"""
    lemma = str(word_shell.get("lemma") or word_shell.get("text") or "").strip()
    if not lemma:
        return word_shell
    existing = elm.find_word_by_lemma(ws.get("words") or [], lemma)
    if existing:
        return apply_word_favorite(ws, existing, fav_type=fav_type, fav_source=fav_source)
    apply_word_favorite(ws, word_shell, fav_type=fav_type, fav_source=fav_source)
    elm.migrate_word_shape(word_shell)
    ws.setdefault("words", []).append(word_shell)
    return word_shell


def set_word_favorite_state(
    ws: Dict[str, Any],
    lemma: str,
    fav_type: Optional[str],
    *,
    fav_source: str = "search",
    word_shell: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """划词弹窗 / 查词小窗：设置收藏类型；空 = 从 words[] 删除词条。"""
    lemma = str(lemma or "").strip()
    if not lemma:
        return word_shell or elm.default_word_shell("")
    if not fav_type or fav_type in ("none", ""):
        removed = unfavorite_word_by_lemma(ws, lemma)
        return removed or elm.default_word_shell(lemma)
    existing = elm.find_word_by_lemma(ws.get("words") or [], lemma)
    if existing:
        return apply_word_favorite(ws, existing, fav_type=fav_type, fav_source=fav_source)
    shell = word_shell or elm.default_word_shell(lemma)
    return add_word_favorite(ws, shell, fav_type=fav_type, fav_source=fav_source)


def toggle_wordbook_favorite(
    ws: Dict[str, Any],
    lemma: str,
    want: bool,
    *,
    fav_type: str = "yellow",
    fav_source: str = "wordbook",
) -> bool:
    """词书内收藏切换；取消 = 删除 words[] 条目。"""
    words = ws.setdefault("words", [])
    existing = elm.find_word_by_lemma(words, lemma)
    if want:
        ft = fav_type if fav_type in ("yellow", "red") else "yellow"
        if existing:
            apply_word_favorite(ws, existing, fav_type=ft, fav_source=fav_source)
        else:
            w = elm.default_word_shell(lemma)
            w["source"] = "wordbook"
            add_word_favorite(ws, w, fav_type=ft, fav_source=fav_source)
        return True
    if existing:
        unfavorite_word_entry(ws, existing)
    return False


def word_unfavorite_button_label() -> str:
    return "取消收藏（删除词条）"


def sentence_unstar_button_label() -> str:
    return "取消星标"
