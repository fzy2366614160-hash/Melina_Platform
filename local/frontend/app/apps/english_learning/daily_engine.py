"""每日测试引擎。

负责：
1. 生成每日计划（复习词 + 新词 + 口语题 + 写作题 + 阅读 + 听力）
2. 新词延伸查找（关联今日主题与现有词库）
3. 听说读写四练任务编排
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Dict, List, Optional

from app.apps.english_learning.config import get_daily_config, is_llm_ready
from app.apps.english_learning.review_scheduler import (
    ensure_review,
    get_due_words,
    get_review_stats,
)


def _today_str() -> str:
    return date.today().isoformat()


def _now_str() -> str:
    return datetime.now().isoformat(timespec="seconds")


class DailyEngine:
    """每日测试引擎。"""

    def __init__(self, workspace: Dict[str, Any]) -> None:
        self._ws = workspace
        self._cfg = get_daily_config()

    # ---------- 每日计划 ----------

    def get_or_create_today_plan(self) -> Dict[str, Any]:
        """获取或创建今日计划。"""
        try:
            from app.apps.english_learning.widgets.daily_plan_view import get_today_plan, home_plan_overview

            if get_today_plan(self._ws):
                overview = home_plan_overview(self._ws)
                return {
                    "date": overview.get("date", _today_str()),
                    "review_word_ids": [""] * int(overview.get("review_count", 0) or 0),
                    "new_word_ids": [""] * int(overview.get("new_count", 0) or 0),
                    "practice_logs": overview.get("practice_logs") or {},
                    "stats": overview.get("stats") or {},
                }
        except Exception:
            pass
        plans = self._ws.setdefault("daily_plans", [])
        if not isinstance(plans, list):
            plans = []
            self._ws["daily_plans"] = plans

        today = _today_str()
        for p in plans:
            if isinstance(p, dict) and str(p.get("date", "")) == today:
                return p

        plan = self._build_today_plan()
        plans.append(plan)
        return plan

    def _build_today_plan(self) -> Dict[str, Any]:
        today = _today_str()
        words = self._ws.get("words") or []
        cfg = self._cfg

        # 1. 今日复习词
        review_limit = int(cfg.get("review_count_per_day", 20))
        review_words = get_due_words(words, limit=review_limit)
        review_word_ids = [str(w.get("id", "")) for w in review_words]

        # 2. 今日新词（占位，需 AI 延伸查找后填充）
        new_limit = int(cfg.get("new_words_per_day", 10))

        # 3. 主题：从口语场景 / 写作文档抽，否则用默认题库
        speaking_topic = ""
        writing_topic = ""
        reading_article = ""

        scenes = [s for s in (self._ws.get("spoken_scenes") or []) if isinstance(s, dict)]
        if scenes:
            sc = scenes[0]
            speaking_topic = (
                f"Describe a situation related to 「{sc.get('category','')} / {sc.get('title','')}」. "
                f"Speak for 1–2 minutes with reasons and examples."
            )
        else:
            speaking_topic = (
                "Part 2 cue card: Describe a skill you want to learn. "
                "You should say: what it is, why you want to learn it, how you would learn it, "
                "and how it would help you."
            )

        excerpts = [e for e in (self._ws.get("writing_excerpts") or []) if isinstance(e, dict)]
        if excerpts:
            ex = excerpts[0]
            writing_topic = (
                f"Write an essay on theme「{ex.get('theme','其他')}」"
                f"{(' — ' + str(ex.get('title',''))) if ex.get('title') else ''}."
                " Use formal academic style (IELTS Task 2). Aim ≥250 words."
            )
        else:
            writing_topic = (
                "IELTS Writing Task 2: Some people think technology makes life more complicated. "
                "To what extent do you agree or disagree? Write at least 250 words."
            )

        # 阅读：优先完整词释义合成短文
        try:
            from app.apps.english_learning.model import word_eligible_for_review

            complete = [w for w in words if isinstance(w, dict) and word_eligible_for_review(w)]
        except Exception:
            complete = []
        if complete:
            lines = []
            for w in complete[:6]:
                lemma = str(w.get("lemma", "") or "")
                defin = ""
                for m in w.get("meanings") or []:
                    if isinstance(m, dict) and m.get("definition"):
                        defin = str(m.get("definition"))
                        break
                lines.append(f"{lemma}: {defin}")
            reading_article = (
                "Read the glossary and then answer questions in your notes.\n\n" + "\n".join(lines)
            )
        else:
            reading_article = (
                "Urban planning increasingly prioritises walkability and public transport. "
                "Advocates argue that compact cities reduce emissions and improve public health, "
                "while critics worry about housing affordability and congestion during transitions. "
                "Evaluate both views and give your own opinion."
            )

        plan: Dict[str, Any] = {
            "id": f"dp_{today.replace('-', '')}",
            "date": today,
            "review_word_ids": review_word_ids,
            "new_word_ids": [],
            "new_word_candidates": [],
            "speaking_topic": speaking_topic,
            "writing_topic": writing_topic,
            "reading_article": reading_article,
            "listening_ids": [],
            "practice_logs": {
                "listening": {"done": False, "score": 0},
                "speaking": {"done": False, "score": 0},
                "reading": {"done": False, "score": 0},
                "writing": {"done": False, "score": 0},
            },
            "stats": get_review_stats(words),
            "created_at": _now_str(),
            "updated_at": _now_str(),
        }
        return plan

    # ---------- 新词延伸查找 ----------

    def suggest_new_words_for_today(self, topic: str = "") -> Dict[str, Any]:
        """根据今日主题 + 现有词库，建议新词。

        需 LLM 支持。返回建议词列表（尚未入库）。
        """
        if not is_llm_ready():
            return {
                "ok": False,
                "error": "LLM 未配置，无法生成新词建议。请在 config 中填写 llm 配置。",
                "suggested_words": [],
            }

        existing = [str(w.get("lemma", "")) for w in (self._ws.get("words") or []) if isinstance(w, dict)]
        count = int(self._cfg.get("new_words_per_day", 10))
        topic_text = topic or self.get_or_create_today_plan().get("speaking_topic", "") or "日常英语学习"

        try:
            from app.apps.english_learning.ai_analyzer import suggest_new_words

            result = suggest_new_words(topic_text, existing, count)
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": str(e), "suggested_words": []}

        # 写入今日计划的候选词
        plan = self.get_or_create_today_plan()
        plan["new_word_candidates"] = result.get("suggested_words", [])
        plan["updated_at"] = _now_str()

        return {"ok": True, "suggested_words": result.get("suggested_words", [])}

    # ---------- 听说读写任务 ----------

    def get_listening_set(self) -> List[Dict[str, Any]]:
        """获取今日听力材料（单词+例句音频）。"""
        plan = self.get_or_create_today_plan()
        review_ids = plan.get("review_word_ids", [])
        words = self._ws.get("words") or []
        id_set = set(review_ids)
        listening: List[Dict[str, Any]] = []
        count = 0
        for w in words:
            if not isinstance(w, dict):
                continue
            if str(w.get("id", "")) not in id_set:
                continue
            # 单词音频
            audio = str(w.get("audio_path", "") or "").strip()
            if audio:
                listening.append({"type": "word", "ref_id": w.get("id", ""), "text": w.get("lemma", ""), "audio": audio})
            # 例句
            for m in w.get("meanings") or []:
                if isinstance(m, dict):
                    for ex in m.get("examples") or []:
                        if isinstance(ex, dict) and ex.get("en"):
                            listening.append(
                                {
                                    "type": "sentence",
                                    "ref_id": w.get("id", ""),
                                    "text": ex.get("en", ""),
                                    "audio": "",
                                }
                            )
            count += 1
            if count >= int(self._cfg.get("listening_count", 5)):
                break
        plan["listening_ids"] = [item["ref_id"] for item in listening]
        return listening

    def mark_practice_done(self, practice_type: str, score: float = 0) -> None:
        """标记某项练习完成。"""
        try:
            from app.apps.english_learning.widgets.daily_plan_view import (
                bump_practice_from_engine,
                get_today_plan,
            )

            if get_today_plan(self._ws):
                bump_practice_from_engine(self._ws, practice_type, score)
                return
        except Exception:  # noqa: BLE001
            pass
        plan = self.get_or_create_today_plan()
        logs = plan.setdefault("practice_logs", {})
        if practice_type in ("listening", "speaking", "reading", "writing"):
            logs[practice_type] = {"done": True, "score": float(score)}
            plan["updated_at"] = _now_str()

    def get_today_summary(self) -> Dict[str, Any]:
        """今日学习总结。"""
        plan = self.get_or_create_today_plan()
        logs = plan.get("practice_logs", {})
        done_count = sum(1 for v in logs.values() if isinstance(v, dict) and v.get("done"))
        return {
            "date": plan.get("date", ""),
            "review_count": len(plan.get("review_word_ids", [])),
            "new_count": len(plan.get("new_word_ids", [])),
            "practice_done": done_count,
            "practice_total": 4,
            "stats": plan.get("stats", {}),
        }
