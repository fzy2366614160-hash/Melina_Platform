"""SM-2 间隔重复算法（SuperMemo-2）。

用于每日复习单词筛选。每个词条维护一个 review 字段：

    word["review"] = {
        "interval": 0,        # 下次复习间隔（天）
        "repetition": 0,       # 已连续答对次数
        "ease_factor": 2.5,    # 难度因子（最小 1.3）
        "next_review": "",     # 下次复习日期 (YYYY-MM-DD)
        "last_review": "",     # 上次复习日期
        "review_count": 0      # 总复习次数
    }

评分等级（q）：
    0-2: 完全不会 -> 重置 repetition=0, interval=1
    3:   勉强回忆 -> repetition=0, interval=1
    4:   有困难   -> repetition+=1, interval 按公式增长
    5:   轻松     -> repetition+=1, interval 按公式增长（ease+0.1）
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional


def default_review() -> Dict[str, Any]:
    return {
        "interval": 0,
        "repetition": 0,
        "ease_factor": 2.5,
        "next_review": date.today().isoformat(),
        "last_review": "",
        "review_count": 0,
    }


def ensure_review(word: Dict[str, Any]) -> None:
    """确保词条有 review 字段。"""
    if not isinstance(word.get("review"), dict):
        word["review"] = default_review()
    else:
        r = word["review"]
        r.setdefault("interval", 0)
        r.setdefault("repetition", 0)
        r.setdefault("ease_factor", 2.5)
        r.setdefault("next_review", date.today().isoformat())
        r.setdefault("last_review", "")
        r.setdefault("review_count", 0)


def update_review(word: Dict[str, Any], quality: int) -> None:
    """根据用户答题质量更新复习数据。

    Args:
        word: 词条
        quality: 答题质量 0-5
            0-2: 不会 / 3: 勉强 / 4: 困难 / 5: 轻松
    """
    ensure_review(word)
    r = word["review"]
    q = max(0, min(5, int(quality)))

    today = date.today()
    r["last_review"] = today.isoformat()
    r["review_count"] = int(r.get("review_count", 0)) + 1

    if q < 3:
        # 答错或不会：重置
        r["repetition"] = 0
        r["interval"] = 1
    else:
        # 答对
        rep = int(r.get("repetition", 0)) + 1
        r["repetition"] = rep
        if rep == 1:
            r["interval"] = 1
        elif rep == 2:
            r["interval"] = 6
        else:
            r["interval"] = max(1, round(int(r.get("interval", 1)) * float(r.get("ease_factor", 2.5))))

        # 更新难度因子
        ef = float(r.get("ease_factor", 2.5)) + (0.1 - (5 - q) * (0.08 + (5 - q) * 0.02))
        r["ease_factor"] = max(1.3, round(ef, 2))

    next_date = today + timedelta(days=int(r["interval"]))
    r["next_review"] = next_date.isoformat()


def is_due(word: Dict[str, Any], on_date: Optional[date] = None) -> bool:
    """判断词条是否到复习时间。"""
    ensure_review(word)
    r = word["review"]
    next_str = str(r.get("next_review", "") or "").strip()
    if not next_str:
        return True
    target = on_date or date.today()
    try:
        next_date = date.fromisoformat(next_str)
        return next_date <= target
    except ValueError:
        return True


def get_due_words(words: List[Dict[str, Any]], limit: int = 20, on_date: Optional[date] = None) -> List[Dict[str, Any]]:
    """获取今日待复习词条列表（按到期日排序；仅完整词条）。"""
    from app.apps.english_learning.model import word_eligible_for_review

    due: List[Dict[str, Any]] = []
    for w in words:
        if not isinstance(w, dict):
            continue
        if not word_eligible_for_review(w):
            continue
        if is_due(w, on_date):
            due.append(w)
    # 按到期日排序
    due.sort(
        key=lambda w: str(w.get("review", {}).get("next_review", ""))
    )
    return due[:limit]


def get_review_stats(words: List[Dict[str, Any]]) -> Dict[str, Any]:
    """统计复习数据。"""
    total = 0
    due_today = 0
    learned = 0
    new_count = 0
    today = date.today()
    for w in words:
        if not isinstance(w, dict):
            continue
        total += 1
        ensure_review(w)
        r = w["review"]
        if r.get("review_count", 0) == 0:
            new_count += 1
        else:
            learned += 1
        if is_due(w, today):
            due_today += 1
    return {
        "total": total,
        "new": new_count,
        "learned": learned,
        "due_today": due_today,
    }
