# -*- coding: utf-8 -*-
"""作文前后文对比。按句子对齐，再按词判断是局部改动还是整句改写。"""

from __future__ import annotations

import difflib
import re
from typing import Any, Dict, List

from PySide2.QtCore import QEvent, Qt
from PySide2.QtGui import QColor, QTextCharFormat, QTextCursor
from PySide2.QtWidgets import QFrame, QLabel, QTextEdit, QVBoxLayout

from app.common.typography import FONT_XS, label_css

_SPLIT = re.compile(r"([.!?。！？]+(?:\s+)?|\n+)")
_TOK = re.compile(r"\s+|\w+|[^\w\s]", re.UNICODE)


def split_sentences(text: str) -> List[str]:
    if not text:
        return []
    parts = _SPLIT.split(text)
    out: List[str] = []
    buf = ""
    for part in parts:
        if not part:
            continue
        if _SPLIT.fullmatch(part):
            buf += part
            out.append(buf)
            buf = ""
        else:
            if buf:
                out.append(buf)
            buf = part
    if buf:
        out.append(buf)
    return out


def _tokens(text: str) -> List[str]:
    return _TOK.findall(text or "")


def _is_word(tok: str) -> bool:
    return bool(tok) and not tok.isspace() and bool(re.fullmatch(r"\w+", tok))


def _changed_word_count(original: str, revised: str) -> int:
    ow = [t for t in _tokens(original) if _is_word(t)]
    rw = [t for t in _tokens(revised) if _is_word(t)]
    sm = difflib.SequenceMatcher(None, ow, rw, autojunk=False)
    changed = 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        changed += max(i2 - i1, j2 - j1, 1)
    return changed


def build_revised(essay: str, grade: Dict[str, Any]) -> str:
    """用批改结果里的原句/改句做文本替换，得到修改后全文。"""
    text = essay or ""
    for sent in (grade or {}).get("sentences") or []:
        if not isinstance(sent, dict):
            continue
        orig = str(sent.get("original") or "")
        rev = str(sent.get("revised") or "")
        if orig and rev and orig in text:
            text = text.replace(orig, rev, 1)
    return text


_CRITERIA = (
    ("task_response", "任务回应"),
    ("coherence", "连贯与衔接"),
    ("lexical", "词汇资源"),
    ("grammar", "语法多样性与准确性"),
)
_FUNCTION = {
    "a", "an", "the", "in", "on", "at", "of", "to", "for", "by", "with",
    "from", "and", "or", "as", "into", "over", "than", "about",
}
_WORD = re.compile(r"[A-Za-z0-9]+(?:[-'’][A-Za-z0-9]+)*")


def ielts_band(value: Any) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return -1
    if num < 0 or num > 9:
        return -1
    return round(num * 2) / 2


def round_overall(bands: List[float]) -> float:
    """四项平均后按雅思规则取到 0.5，.25 和 .75 向上进。"""
    avg = sum(bands) / len(bands)
    return int(avg * 2 + 0.5) / 2


def criterion_rows(grade: Dict[str, Any]) -> List[Dict[str, Any]]:
    scores = grade.get("scores") if isinstance(grade.get("scores"), dict) else {}
    rows: List[Dict[str, Any]] = []
    for key, label in _CRITERIA:
        raw = scores.get(key)
        comment = ""
        if isinstance(raw, dict):
            band = ielts_band(raw.get("band"))
            comment = str(raw.get("comment") or "").strip()
        else:
            band = ielts_band(raw)
        if band < 0 and not comment:
            continue
        rows.append({"key": key, "label": label, "band": band, "comment": comment})
    return rows


def _words(text: str) -> List[str]:
    return _WORD.findall(text or "")


def _can_collapse(words: List[str]) -> bool:
    if len(words) < 2:
        return False
    low = [w.lower() for w in words]
    function = sum(1 for w in low if w in _FUNCTION or w == "more")
    repeated = len(low) != len(set(low))
    return function >= len(words) - 1 or repeated


def _split_replace(old: List[str], new: List[str]) -> List[tuple]:
    """把一大段替换拆成教师眼里的一条条修改。返回相对下标。"""
    n, m = len(old), len(new)
    if n == 0 or m == 0:
        return []
    inf = 10 ** 6
    dp = [[inf] * (m + 1) for _ in range(n + 1)]
    prev: List[List[Optional[tuple]]] = [[None] * (m + 1) for _ in range(n + 1)]
    dp[0][0] = 0
    for i in range(n + 1):
        for j in range(m + 1):
            if dp[i][j] >= inf:
                continue
            if i < n and j < m and dp[i][j] + 1 < dp[i + 1][j + 1]:
                dp[i + 1][j + 1] = dp[i][j] + 1
                prev[i + 1][j + 1] = (i, j, "sub")
            if i < n and dp[i][j] + 1 < dp[i + 1][j]:
                dp[i + 1][j] = dp[i][j] + 1
                prev[i + 1][j] = (i, j, "del")
            if j < m and dp[i][j] + 1 < dp[i][j + 1]:
                dp[i][j + 1] = dp[i][j] + 1
                prev[i][j + 1] = (i, j, "ins")
            if j < m:
                for k in range(2, min(4, n - i) + 1):
                    if not _can_collapse(old[i:i + k]):
                        continue
                    if dp[i][j] + 1 < dp[i + k][j + 1]:
                        dp[i + k][j + 1] = dp[i][j] + 1
                        prev[i + k][j + 1] = (i, j, "col")
            if i < n:
                for k in range(2, min(3, m - j) + 1):
                    if dp[i][j] + 1 < dp[i + 1][j + k]:
                        dp[i + 1][j + k] = dp[i][j] + 1
                        prev[i + 1][j + k] = (i, j, "exp")
    if dp[n][m] >= inf:
        return [(0, n, 0, m)]
    spans: List[tuple] = []
    i, j = n, m
    while i or j:
        step = prev[i][j]
        if step is None:
            break
        pi, pj, kind = step
        if kind in ("sub", "col", "exp"):
            spans.append((pi, i, pj, j))
        i, j = pi, pj
    spans.reverse()
    return spans


def extract_change_pairs(original: str, revised: str) -> List[Dict[str, str]]:
    """从改前改后抽出真正换掉的词或短语。单个介词会带上后面的实词。"""
    ow = _words(original)
    rw = _words(revised)
    if not ow or not rw:
        return []
    sm = difflib.SequenceMatcher(
        None, [w.lower() for w in ow], [w.lower() for w in rw], autojunk=False,
    )
    ops = list(sm.get_opcodes())
    pairs: List[Dict[str, str]] = []
    for idx, (tag, i1, i2, j1, j2) in enumerate(ops):
        if tag == "equal":
            continue
        for a, b, c, d in _split_replace(ow[i1:i2], rw[j1:j2]):
            end_i, end_j = i1 + b, j1 + d
            start_i, start_j = i1 + a, j1 + c
            one_function = (end_i - start_i) == 1 and ow[start_i].lower() in _FUNCTION
            if one_function and idx + 1 < len(ops) and ops[idx + 1][0] == "equal":
                _, n1, n2, m1, m2 = ops[idx + 1]
                take = 0
                limit = min(3, n2 - n1, m2 - m1)
                while take < limit:
                    take += 1
                    if ow[n1 + take - 1].lower() not in _FUNCTION and len(ow[n1 + take - 1]) > 3:
                        break
                end_i = i2 + take
                end_j = j2 + take
            old = " ".join(ow[start_i:end_i]).strip()
            new = " ".join(rw[start_j:end_j]).strip()
            if not old or not new or old.lower() == new.lower():
                continue
            pairs.append({"original": old, "revised": new, "reason": ""})
    return pairs


def _reason_map(grade: Dict[str, Any]) -> Dict[str, str]:
    found: Dict[str, str] = {}
    for item in grade.get("changes") or []:
        if not isinstance(item, dict):
            continue
        word = str(item.get("original") or "").strip().lower()
        reason = str(item.get("reason") or "").strip()
        if word and reason:
            found[word] = reason
    for item in grade.get("replacements") or []:
        if not isinstance(item, dict):
            continue
        word = str(item.get("word") or "").strip().lower()
        reason = str(item.get("reason") or "").strip()
        if word and reason and word not in found:
            found[word] = reason
    return found


def _reason_for(original: str, reasons: Dict[str, str]) -> str:
    key = (original or "").strip().lower()
    if key in reasons:
        return reasons[key]
    for word, reason in reasons.items():
        if key and (key in word or word in key):
            return reason
    return ""


def grade_change_pairs(
    grade: Dict[str, Any], original: str = "", revised: str = "",
) -> List[Dict[str, str]]:
    """批改记录里的修改对。优先用改前改后的实际替换，原因用批改里已经写的。"""
    grade = grade or {}
    pairs: List[Dict[str, str]] = []
    sentences = [s for s in (grade.get("sentences") or []) if isinstance(s, dict)]
    if sentences:
        for sent in sentences:
            pairs.extend(extract_change_pairs(
                str(sent.get("original") or ""), str(sent.get("revised") or ""),
            ))
    elif original or revised:
        pairs.extend(extract_change_pairs(original, revised))
    reasons = _reason_map(grade)
    seen = set()
    out: List[Dict[str, str]] = []
    for pair in pairs:
        key = (pair["original"].lower(), pair["revised"].lower())
        if key in seen:
            continue
        seen.add(key)
        item = dict(pair)
        item["reason"] = _reason_for(pair["original"], reasons)
        out.append(item)
    if out:
        return out
    revised_l = (revised or "").lower()
    for item in grade.get("replacements") or []:
        if not isinstance(item, dict):
            continue
        word = str(item.get("word") or "").strip()
        alts = [str(x).strip() for x in (item.get("replacements") or []) if str(x).strip()]
        if not word or not alts:
            continue
        chosen = next((alt for alt in alts if alt.lower() in revised_l), alts[0])
        key = (word.lower(), chosen.lower())
        if key in seen:
            continue
        seen.add(key)
        out.append({
            "original": word,
            "revised": chosen,
            "reason": str(item.get("reason") or "").strip(),
        })
    return out


def comment_plain(grade: Dict[str, Any]) -> str:
    if not isinstance(grade, dict) or not grade or grade.get("error"):
        return "暂无评语"
    lines: List[str] = []
    rows = criterion_rows(grade)
    bands = [row["band"] for row in rows if row["band"] >= 0]
    if len(bands) == 4:
        lines.append(f"总分 {round_overall(bands)}")
    else:
        band = grade.get("band", "")
        if band != "" and band is not None:
            lines.append(f"总分 {band}")
        lines.append("四项分数还没有按雅思打分表分开写。重新提交后会给出。")
    for row in rows:
        band_txt = f"{row['band']:g} 分" if row["band"] >= 0 else "未评分"
        lines.append(f"{row['label']} {band_txt}")
        if row["comment"]:
            lines.append(row["comment"])
    summary = str(grade.get("summary") or "").strip()
    if summary:
        lines.append(summary)
    logic = str(grade.get("logic") or "").strip()
    if logic:
        lines.append("逻辑：" + logic)
    wording = str(grade.get("word_choice") or "").strip()
    if wording:
        lines.append("用词：" + wording)
    for para in grade.get("paragraphs") or []:
        if not isinstance(para, dict):
            continue
        idx = para.get("index", "")
        comment = str(para.get("comment") or "").strip()
        para_logic = str(para.get("logic") or "").strip()
        if comment or para_logic:
            lines.append(f"第 {idx} 段：{comment}" + (f"（逻辑：{para_logic}）" if para_logic else ""))
    for pair in grade_change_pairs(grade):
        line = f"{pair['original']} → {pair['revised']}"
        if pair.get("reason"):
            line += "：" + pair["reason"]
        lines.append(line)
    return "\n".join(lines) if lines else "暂无评语"


def _fmt(kind: str, tip: str = "") -> QTextCharFormat:
    fmt = QTextCharFormat()
    if kind == "add":
        fmt.setBackground(QColor("#166534"))
        fmt.setForeground(QColor("#dcfce7"))
    elif kind == "del":
        fmt.setBackground(QColor("#991b1b"))
        fmt.setForeground(QColor("#fee2e2"))
    elif kind == "mod":
        fmt.setBackground(QColor("#1d4ed8"))
        fmt.setForeground(QColor("#dbeafe"))
        if tip:
            fmt.setToolTip(tip)
    return fmt


class _DiffTip(QFrame):
    """对照区自己的悬浮说明，不使用系统 tooltip。"""

    def __init__(self) -> None:
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setObjectName("DiffTip")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        self._label = QLabel()
        self._label.setWordWrap(True)
        self._label.setMaximumWidth(360)
        self._label.setStyleSheet(label_css(FONT_XS, "#e2e8f0"))
        lay.addWidget(self._label)
        self.setStyleSheet(
            "QFrame#DiffTip { background:#0f172a; border:1px solid #334155; border-radius:8px; }"
        )

    def show_text(self, global_pos, text: str) -> None:
        self._label.setText(text)
        self.adjustSize()
        self.move(global_pos.x() + 12, global_pos.y() + 16)
        self.show()


class DiffText(QTextEdit):
    """只读对照区。增绿删红，悬停用自制浮层显示被替换的原文。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setReadOnly(True)
        self.setFrameShape(self.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setStyleSheet(
            "QTextEdit { background:transparent; border:none; color:#e2e8f0; padding:8px; }"
        )
        from app.common.typography import font

        self.setFont(font(FONT_XS))
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.viewport().installEventFilter(self)
        self._tip = _DiffTip()

    def eventFilter(self, watched, event) -> bool:  # type: ignore[override]
        if watched is self.viewport() and event.type() == QEvent.MouseMove:
            cur = self.cursorForPosition(event.pos())
            tip = cur.charFormat().toolTip()
            if tip:
                self._tip.show_text(event.globalPos(), tip)
            elif self._tip.isVisible():
                self._tip.hide()
        elif watched is self.viewport() and event.type() == QEvent.Leave:
            self._tip.hide()
        return super().eventFilter(watched, event)


def _insert(cursor: QTextCursor, text: str, kind: str = "", tip: str = "") -> None:
    if not text:
        return
    if kind:
        cursor.insertText(text, _fmt(kind, tip))
    else:
        cursor.insertText(text)


def _insert_changed(cursor: QTextCursor, original: str, revised: str) -> None:
    """按字符串比对标注：相同原文保留，删掉的标红，加上的标绿。"""
    if (original or "") == (revised or ""):
        _insert(cursor, original or revised or "")
        return
    ot = _tokens(original)
    rt = _tokens(revised)
    sm = difflib.SequenceMatcher(None, ot, rt, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        old = "".join(ot[i1:i2])
        new = "".join(rt[j1:j2])
        if tag == "equal":
            _insert(cursor, old)
        elif tag == "insert":
            _insert(cursor, new, "add")
        elif tag == "delete":
            _insert(cursor, old, "del")
        else:
            _insert(cursor, old, "del")
            _insert(cursor, new, "add", "原文：" + (old.strip() or old))


def fill_diff(edit: QTextEdit, original: str, revised: str) -> None:
    edit.clear()
    cursor = edit.textCursor()
    cursor.beginEditBlock()
    left = split_sentences(original or "")
    right = split_sentences(revised or "")
    sm = difflib.SequenceMatcher(
        None,
        [s.strip() for s in left],
        [s.strip() for s in right],
        autojunk=False,
    )
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for sent in left[i1:i2]:
                _insert(cursor, sent)
        elif tag == "insert":
            for sent in right[j1:j2]:
                _insert(cursor, sent, "add")
        elif tag == "delete":
            for sent in left[i1:i2]:
                _insert(cursor, sent, "del")
        else:
            old = left[i1:i2]
            new = right[j1:j2]
            n = min(len(old), len(new))
            for k in range(n):
                _insert_changed(cursor, old[k], new[k])
            for sent in old[n:]:
                _insert(cursor, sent, "del")
            for sent in new[n:]:
                _insert(cursor, sent, "add")
    cursor.endEditBlock()


def fill_plain(edit: QTextEdit, text: str) -> None:
    edit.clear()
    cursor = edit.textCursor()
    cursor.insertText(text or "")
