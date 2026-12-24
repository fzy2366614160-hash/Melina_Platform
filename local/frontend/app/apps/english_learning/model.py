"""英语学习应用：学习卡片系统数据结构（Word / Meaning / Example / WordRef）。"""

from __future__ import annotations

import random
import uuid
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    # Windows 上 datetime.now() 精度仅约 15ms，批量生成必须加随机后缀防碰撞
    return f"{prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}_{uuid.uuid4().hex[:8]}"


def sample_workspace() -> Dict[str, Any]:
    """内置示例词条 progress，便于首次体验「学习卡片系统」UI。"""
    w_progress = {
        "id": "w_sample_progress",
        "lemma": "progress",
        "phonetic_uk": "/ˈprəʊɡres/",
        "phonetic_us": "/ˈprɑːɡres/",
        "pos_summary": "n. / v.",
        "meanings": [
            {
                "id": "m_progress_1",
                "pos": "n.",
                "definition": "进步；进展",
                "frequency_rank": 1,
                "examples": [
                    {
                        "id": "e_progress_1",
                        "en": "We made steady progress this week.",
                        "zh": "我们这周稳步推进。",
                        "source": "network",
                    },
                    {
                        "id": "e_progress_2",
                        "en": "The report shows clear progress.",
                        "zh": "报告显示了明显进展。",
                        "source": "network",
                    },
                ],
            },
            {
                "id": "m_progress_2",
                "pos": "v.",
                "definition": "取得进展；推进",
                "frequency_rank": 2,
                "examples": [
                    {
                        "id": "e_progress_3",
                        "en": "The project progressed faster than expected.",
                        "zh": "项目推进速度超出预期。",
                        "source": "network",
                    },
                    {
                        "id": "e_progress_4",
                        "en": "She is progressing in her writing skills.",
                        "zh": "她的写作能力正在提升。",
                        "source": "network",
                    },
                ],
            },
        ],
        "synonym_refs": [
            {"word_id": "", "term": "advance", "note": "更强调向前推进"},
            {"word_id": "", "term": "improve", "note": "更强调质量提升"},
        ],
        "confusing_refs": [
            {"word_id": "", "term": "process", "note": "process 是“过程”，progress 是“进展”"},
            {"word_id": "", "term": "proceed", "note": "proceed 是“继续进行”，不等于“取得进步”"},
            {"word_id": "", "term": "development", "note": "development 偏“发展过程”，progress 偏“进步结果”"},
        ],
        "writing_replacements": [
            {"from": "make progress", "to": "advance", "note": "更紧凑、更书面"},
            {"from": "get better", "to": "improve", "note": "学术写作中更正式"},
        ],
        "audio_path": "",
        "notes": "",
        "custom_definition": False,
        "favorited": True,
        "created_at": _now(),
    }
    return {
        "version": 2,
        "current_word_id": w_progress["id"],
        "current_plan_id": "",
        "words": [w_progress],
        "plans": [
            {"id": "p_sample_daily", "title": "每日计划 · 示例", "word_ids": [w_progress["id"]]},
            {"id": "p_sample_cet4", "title": "CET4 核心词", "word_ids": [w_progress["id"]]},
        ],
        "sentences": [
            {
                "id": "s_sample_1",
                "en": "Little progress was made at the meeting.",
                "zh": "会议上几乎没有取得进展。",
                "note": "",
            }
        ],
        "audio_clips": [],
    }


def find_word(words: List[Dict[str, Any]], word_id: str) -> Optional[Dict[str, Any]]:
    for w in words:
        if isinstance(w, dict) and str(w.get("id")) == word_id:
            return w
    return None


def find_plan(plans: List[Dict[str, Any]], plan_id: str) -> Optional[Dict[str, Any]]:
    for p in plans:
        if isinstance(p, dict) and str(p.get("id")) == plan_id:
            return p
    return None


def find_word_by_lemma(words: List[Dict[str, Any]], lemma: str) -> Optional[Dict[str, Any]]:
    t = lemma.strip().lower()
    if not t:
        return None
    for w in words:
        if isinstance(w, dict) and str(w.get("lemma", "")).strip().lower() == t:
            return w
    return None


def fav_type_of(word: Dict[str, Any]) -> str:
    """返回收藏类型：''（未收藏）/ 'yellow'（检索收藏）/ 'red'（应用加强型）。"""
    if not isinstance(word, dict) or not word.get("favorited"):
        return ""
    t = str(word.get("fav_type", "") or "").strip()
    return t if t in ("yellow", "red") else "yellow"


def is_red_fav(word: Dict[str, Any]) -> bool:
    return fav_type_of(word) == "red"


def is_yellow_fav(word: Dict[str, Any]) -> bool:
    return fav_type_of(word) == "yellow"


def fav_source_of(word: Dict[str, Any]) -> str:
    """返回收藏来源：'' / 'search' / 'wordbook' / 'filter' / 'review'。"""
    if not isinstance(word, dict):
        return ""
    return str(word.get("fav_source", "") or "").strip()


# ── 艾宾浩斯遗忘曲线 ──────────────────────────────────────────────────────────
# 每个节点是 (复习方法, 通过后间隔天数)。
# 方法：1 认识/不认识；2 认识/不认识+造句；3 听写单词+造句；4 听写自己写过的例句+造句。
# 最后一格间隔为 0：通过后曲线完成，不再排期。
# 应用单词 5 个节点 2,3,4,4,4，间隔 1/3/7/14 天。
# 生单词 7 个节点 1,1,2,3,3,4,4，间隔 1/3/5/7/14/21 天。
REVIEW_NODES: Dict[str, List[tuple]] = {
    "red": [(2, 1), (3, 3), (4, 7), (4, 14), (4, 0)],
    "yellow": [(1, 1), (1, 3), (2, 5), (3, 7), (3, 14), (4, 21), (4, 0)],
}

# 兼容旧调用：只取间隔天数。
EBBINGHAUS_CURVES: Dict[str, List[int]] = {
    key: [int(interval) for _method, interval in nodes]
    for key, nodes in REVIEW_NODES.items()
}


def review_nodes_for(word: Dict[str, Any]) -> List[tuple]:
    """该词的复习节点：(方法, 通过后间隔天数)。"""
    ft = fav_type_of(word) if isinstance(word, dict) else ""
    return list(REVIEW_NODES.get("red" if ft == "red" else "yellow"))


def review_curve_for(word: Dict[str, Any]) -> List[int]:
    """返回该词各节点通过后的间隔（天）。最后一格 0 表示通过后完成。"""
    return [int(interval) for _method, interval in review_nodes_for(word)]


def review_method_for(word: Dict[str, Any]) -> int:
    """当前到期复习该用的方法。曲线已完成时返回 0。"""
    nodes = review_nodes_for(word)
    if not nodes:
        return 1
    r = ensure_review(word)
    if r.get("complete"):
        return 0
    rep = max(0, min(int(r.get("repetition") or 0), len(nodes) - 1))
    return int(nodes[rep][0])


def ebbinghaus_stage_info(word: Dict[str, Any]) -> Dict[str, Any]:
    """艾宾浩斯复习阶段信息（用于进度条展示）。

    repetition 是已经通过的节点数。通过最后一格后 complete=True。
    """
    r = ensure_review(word)
    curve = list(review_curve_for(word))
    rep = max(0, int(r.get("repetition") or 0))
    total = len(curve)
    complete = bool(r.get("complete")) or (total > 0 and rep >= total)
    rep = min(rep, total)
    idx = min(rep, total - 1) if total else 0
    return {
        "curve": curve,
        "repetition": rep,
        "stage_total": total,
        "is_complete": complete,
        "next_interval": curve[idx] if curve and not complete else 0,
        "method": int(review_nodes_for(word)[idx][0]) if curve and not complete else 0,
    }


def set_consider(word: Dict[str, Any], on: bool) -> None:
    """设置单词是否「被考虑」（过滤/复习忽略标记：False=不再考虑）。"""
    if isinstance(word, dict):
        word["consider"] = bool(on)


def ensure_review(word: Dict[str, Any]) -> Dict[str, Any]:
    """确保 word 含合法 review 子结构（SM-2 + 曲线索引）。"""
    if not isinstance(word, dict):
        return {}
    r = word.get("review")
    if not isinstance(r, dict):
        r = {}
        word["review"] = r
    today = datetime.now().date().isoformat()
    for k, v in (
        ("interval", 0),
        ("repetition", 0),
        ("ease_factor", 2.5),
        ("next_review", today),
        ("last_review", ""),
        ("review_count", 0),
    ):
        r.setdefault(k, v)
    return r


def mark_review(word: Dict[str, Any], known: bool) -> str:
    """
    更新艾宾浩斯进度。

    - known=True：用当前节点的间隔排下一次，repetition 加一。
      通过最后一格后标记 complete，不再进入复习。
    - known=False：回到第 1 个节点，间隔取该节点的天数。
    返回下次复习日期 (ISO date 字符串)。
    """
    r = ensure_review(word)
    nodes = review_nodes_for(word)
    today = datetime.now().date()
    rep = max(0, int(r.get("repetition") or 0))
    if known and nodes and rep >= len(nodes):
        r["complete"] = True
        r["next_review"] = "9999-12-31"
        r["last_review"] = today.isoformat()
        return "9999-12-31"
    if known:
        interval = int(nodes[rep][1]) if nodes else 1
        rep += 1
        done = (not nodes) or rep >= len(nodes) or interval <= 0
    else:
        rep = 0
        interval = int(nodes[0][1]) if nodes else 1
        if interval <= 0:
            interval = 1
        done = False
    r["repetition"] = rep
    r["interval"] = interval
    r["complete"] = done
    r["next_review"] = "9999-12-31" if done else (today + timedelta(days=interval)).isoformat()
    r["last_review"] = today.isoformat()
    r["review_count"] = int(r.get("review_count") or 0) + 1
    return str(r["next_review"])


def is_review_due(word: Dict[str, Any], as_of: Optional[Any] = None) -> bool:
    """该词是否到了复习时间（next_review <= as_of）。曲线走完则不再到期。"""
    if not isinstance(word, dict):
        return True
    r = word.get("review")
    if not isinstance(r, dict):
        return True
    if r.get("complete"):
        return False
    nr = str(r.get("next_review") or "")
    if not nr:
        return True
    as_of = as_of or datetime.now().date()
    try:
        return datetime.fromisoformat(nr).date() <= as_of
    except Exception:
        return True


def favorited_lemma_set(ws: Dict[str, Any]) -> set:
    """本地单词表中已收藏(红/黄)词元集合（小写）。"""
    out: set = set()
    for w in (ws.get("words") or []):
        if isinstance(w, dict) and w.get("favorited"):
            t = str(w.get("lemma", "")).strip().lower()
            if t:
                out.add(t)
    return out


def review_pool_all(ws: Dict[str, Any]) -> List[str]:
    """单词书专属复习池：检索收藏的黄星 + 全部红收藏（去重，小写）。"""
    out: List[str] = []
    seen: set = set()
    for w in (ws.get("words") or []):
        if not isinstance(w, dict) or not w.get("favorited"):
            continue
        ft = fav_type_of(w)
        src = fav_source_of(w)
        if ft == "red" or (ft == "yellow" and src == "search"):
            lem = str(w.get("lemma", "")).strip().lower()
            if lem and lem not in seen:
                seen.add(lem)
                out.append(lem)
    return out


def book_review_pool(ws: Dict[str, Any], book_words: List[str], *, require_in_review: bool = False) -> List[str]:
    """
    某词书内的复习池。

    - require_in_review=True（学习模式）：仅取「已加入复习集合」且收藏的词。
    - require_in_review=False（复习/测试模式）：取词书内全部收藏词。
    红/黄收藏一视同仁。
    """
    fav = favorited_lemma_set(ws)
    in_rev = set()
    if require_in_review:
        for w in (ws.get("words") or []):
            if isinstance(w, dict) and w.get("favorited") and w.get("in_review"):
                in_rev.add(str(w.get("lemma", "")).strip().lower())
    out: List[str] = []
    seen: set = set()
    for w in book_words:
        lem = str(w).strip().lower()
        if not lem or lem in seen:
            continue
        if lem not in fav:
            continue
        if require_in_review and lem not in in_rev:
            continue
        seen.add(lem)
        out.append(lem)
    return out



# ── 单词书「学习状态」 ────────────────────────────────────────────────────────

def ensure_wordbook_states(ws: Dict[str, Any]) -> Dict[str, Any]:
    d = ws.get("wordbook_states")
    if not isinstance(d, dict):
        d = {}
        ws["wordbook_states"] = d
    return d


def set_wordbook_learning(ws: Dict[str, Any], book_id: str, on: bool) -> None:
    st = ensure_wordbook_states(ws)
    entry = st.get(book_id)
    if not isinstance(entry, dict):
        entry = {}
        st[book_id] = entry
    entry["learning"] = bool(on)


def is_wordbook_learning(ws: Dict[str, Any], book_id: str) -> bool:
    st = ws.get("wordbook_states") or {}
    entry = st.get(book_id) if isinstance(st, dict) else None
    return bool(entry and isinstance(entry, dict) and entry.get("learning"))


def learning_wordbook_ids(ws: Dict[str, Any]) -> List[str]:
    st = ws.get("wordbook_states") or {}
    if not isinstance(st, dict):
        return []
    return [bid for bid, e in st.items() if isinstance(e, dict) and e.get("learning")]


# ── 今日单词计划（每日计划词汇表）───────────────────────────────────────────────
# 与 daily_plans（听说读写）相互独立；本结构只管「今天要背哪些单词」。

def _word_lemma_map(ws: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """lemma(小写) -> word 记录。"""
    out: Dict[str, Dict[str, Any]] = {}
    for w in (ws.get("words") or []):
        if isinstance(w, dict):
            lem = str(w.get("lemma", "")).strip().lower()
            if lem:
                out[lem] = w
    return out


def is_ebbinghaus_blocked(word: Dict[str, Any]) -> bool:
    """艾宾浩斯封锁：复习窗口未到期（next_review 在未来）→ 不应再抽取。"""
    if not isinstance(word, dict):
        return False
    r = word.get("review")
    if not isinstance(r, dict):
        return False
    nr = str(r.get("next_review") or "")
    if not nr:
        return False
    try:
        return datetime.fromisoformat(nr).date() > date.today()
    except Exception:
        return False


def today_word_plan(ws: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """返回今日单词计划；非今日或为空则返回 None。"""
    p = ws.get("today_word_plan")
    if isinstance(p, dict) and str(p.get("date", "")) == date.today().isoformat():
        return p
    return None


def today_word_plan_exists(ws: Dict[str, Any]) -> bool:
    return today_word_plan(ws) is not None


def _draw_plan_lemmas(
    ws: Dict[str, Any],
    candidate_lemmas: List[str],
    count: int,
    existing_lemmas: Optional[List[str]] = None,
) -> tuple:
    """从候选词元中筛选可抽取集合并随机抽样。

    筛选规则：已收藏 + 未忽略(consider) + 未艾宾浩斯封锁 + (追加时)未今日已收录。
    返回 (chosen_lemmas, available_count)。
    """
    wmap = _word_lemma_map(ws)
    existing = set(existing_lemmas or [])
    pool: List[str] = []
    for lem in candidate_lemmas:
        lem = str(lem).strip().lower()
        if not lem or lem in existing:
            continue
        w = wmap.get(lem)
        if w is None or not w.get("favorited"):
            continue
        if not w.get("consider", True):
            continue
        if is_ebbinghaus_blocked(w):
            continue
        if lem not in pool:
            pool.append(lem)
    n = max(0, int(count))
    chosen = random.sample(pool, min(n, len(pool))) if pool else []
    return chosen, len(pool)


def _resolve_ids(ws: Dict[str, Any], lemmas: List[str]) -> List[str]:
    wmap = _word_lemma_map(ws)
    ids: List[str] = []
    for lem in lemmas:
        w = wmap.get(str(lem).strip().lower())
        if w:
            ids.append(str(w.get("id", "")))
    return ids


def build_today_word_plan(
    ws: Dict[str, Any],
    candidate_lemmas: List[str],
    count: int,
    mode: str = "global",
    sources_meta: Optional[Dict[str, Any]] = None,
) -> tuple:
    """生成（覆盖）今日单词计划。返回 (plan, available_count)。"""
    plan = today_word_plan(ws)
    if plan is None:
        plan = {
            "id": f"twp_{date.today().isoformat().replace('-', '')}",
            "date": date.today().isoformat(),
            "created_at": _now(),
        }
        ws["today_word_plan"] = plan
    _ensure_plan_phase_fields(plan)
    chosen, avail = _draw_plan_lemmas(ws, candidate_lemmas, count, existing_lemmas=None)
    plan["word_ids"] = _resolve_ids(ws, chosen)
    plan["lemmas"] = chosen
    plan["mode"] = mode
    plan["sources"] = sources_meta or {}
    plan["count_requested"] = max(0, int(count))
    plan["available"] = avail
    plan["updated_at"] = _now()
    return plan, avail


def append_today_word_plan(
    ws: Dict[str, Any],
    candidate_lemmas: List[str],
    count: int,
    mode: str = "detailed",
    sources_meta: Optional[Dict[str, Any]] = None,
) -> tuple:
    """追加到今日计划：规避艾宾浩斯封锁 + 今日已收录（集合过滤）。返回 (plan, available_count)。"""
    plan = today_word_plan(ws)
    if plan is None:
        return build_today_word_plan(ws, candidate_lemmas, count, mode, sources_meta)
    _ensure_plan_phase_fields(plan)
    chosen, avail = _draw_plan_lemmas(
        ws, candidate_lemmas, count, existing_lemmas=plan.get("lemmas")
    )
    ids = _resolve_ids(ws, chosen)
    plan["word_ids"] = (plan.get("word_ids") or []) + ids
    plan["lemmas"] = (plan.get("lemmas") or []) + chosen
    plan["available"] = avail
    plan["updated_at"] = _now()
    return plan, avail


def add_lemmas_to_today_word_plan(
    ws: Dict[str, Any],
    chosen_lemmas: List[str],
    sources_meta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """将已抽取好的词元直接并入今日计划（不再二次抽样）。返回 plan。"""
    plan = today_word_plan(ws)
    if plan is None:
        plan = {
            "id": f"twp_{date.today().isoformat().replace('-', '')}",
            "date": date.today().isoformat(),
            "created_at": _now(),
        }
        ws["today_word_plan"] = plan
    _ensure_plan_phase_fields(plan)
    lemmas = list(plan.get("lemmas") or [])
    for lem in chosen_lemmas:
        lem = str(lem).strip().lower()
        if lem and lem not in lemmas:
            lemmas.append(lem)
    plan["lemmas"] = lemmas
    plan["word_ids"] = _resolve_ids(ws, lemmas)
    if sources_meta:
        src = dict(plan.get("sources") or {})
        src.update(sources_meta)
        plan["sources"] = src
    plan["updated_at"] = _now()
    return plan


# ── 今日计划：两阶段复习进度（认识 / 听用）+ 造句记录 ──────────────────────────
# 设计：计划只持有一个主词元列表 lemmas；两个训练阶段各自维护「已完成词元」集合。
# 剩余 = 主列表长度 − 该阶段已完成交集；追加单词只会增大主列表，两阶段剩余同步增加。

def _ensure_plan_phase_fields(plan: Dict[str, Any]) -> None:
    """确保今日计划含两阶段进度与造句记录字段。"""
    plan.setdefault("recognize_done", [])
    plan.setdefault("listenuse_done", [])
    plan.setdefault("sentence_logs", [])


def recognize_remaining_lemmas(ws: Dict[str, Any]) -> List[str]:
    """认识训练尚未完成的词元（随机顺序池）。"""
    p = today_word_plan(ws)
    if not p:
        return []
    all_lemmas = list(p.get("lemmas") or [])
    done = {str(x).strip().lower() for x in (p.get("recognize_done") or [])}
    return [lem for lem in all_lemmas if str(lem).strip().lower() not in done]


def recognize_remaining(ws: Dict[str, Any]) -> int:
    return len(recognize_remaining_lemmas(ws))


def listenuse_remaining_lemmas(ws: Dict[str, Any]) -> List[str]:
    """听用训练尚未完成的词元（听写 + 造句）。"""
    p = today_word_plan(ws)
    if not p:
        return []
    all_lemmas = list(p.get("lemmas") or [])
    done = {str(x).strip().lower() for x in (p.get("listenuse_done") or [])}
    return [lem for lem in all_lemmas if str(lem).strip().lower() not in done]


def listenuse_remaining(ws: Dict[str, Any]) -> int:
    return len(listenuse_remaining_lemmas(ws))


def mark_recognize_done(ws: Dict[str, Any], lemmas: List[str]) -> None:
    """批量标记认识训练完成（去重）。"""
    p = today_word_plan(ws)
    if not p:
        return
    _ensure_plan_phase_fields(p)
    done = {str(x).strip().lower() for x in (p.get("recognize_done") or [])}
    for lem in lemmas or []:
        lem = str(lem).strip().lower()
        if lem and lem not in done:
            done.add(lem)
            p["recognize_done"].append(lem)


def mark_listenuse_done(ws: Dict[str, Any], lemma: str) -> None:
    """标记单个词元的听用训练完成（拼写正确即计为完成）。"""
    p = today_word_plan(ws)
    if not p:
        return
    _ensure_plan_phase_fields(p)
    lem = str(lemma).strip().lower()
    if not lem:
        return
    done = {str(x).strip().lower() for x in (p.get("listenuse_done") or [])}
    if lem not in done:
        done.add(lem)
        p["listenuse_done"].append(lem)


def add_sentence_log(ws: Dict[str, Any], lemma: str, sentence: str) -> Dict[str, Any]:
    """记录一次造句（听用训练拼写正确后）。返回该记录 dict。"""
    p = today_word_plan(ws)
    if not p:
        return {}
    _ensure_plan_phase_fields(p)
    log = {
        "id": new_id("sl"),
        "lemma": str(lemma).strip().lower(),
        "sentence": str(sentence).strip(),
        "created_at": _now(),
        "grade": None,
        "graded_at": "",
    }
    p.setdefault("sentence_logs", []).append(log)
    return log


def get_sentence_logs(ws: Dict[str, Any]) -> List[Dict[str, Any]]:
    p = today_word_plan(ws)
    return list(p.get("sentence_logs") or []) if p else []


def set_sentence_grade(ws: Dict[str, Any], log_id: str, grade: Dict[str, Any]) -> None:
    """写入某条造句的 AI 批改结果。"""
    p = today_word_plan(ws)
    if not p:
        return
    for log in (p.get("sentence_logs") or []):
        if isinstance(log, dict) and str(log.get("id", "")) == str(log_id):
            log["grade"] = grade
            log["graded_at"] = _now()
            return


def default_word_shell(lemma: str) -> Dict[str, Any]:
    return {
        "id": new_id("w"),
        "lemma": lemma.strip()[:120],
        "phonetic_uk": "",
        "phonetic_us": "",
        "pos_summary": "",
        "meanings": [],
        "synonym_refs": [],
        "confusing_refs": [],
        "writing_replacements": [],
        "audio_path": "",
        "notes": "",
        "custom_definition": False,  # 新词默认非自定义；开启后不爬取覆盖释义
        "favorited": False,
        "fav_type": "",              # 收藏类型: ""(未/默认黄) | "yellow"(检索收藏) | "red"(应用加强型)
        "fav_source": "",            # 收藏来源: "" | "search"(搜索栏) | "wordbook"(单词书浏览) | "filter"(过滤模式) | "review"(学习模式)
        "starred_example_ids": [],  # 关联到 sentences_v2 的例句 ID 列表
        "variant_words": [],         # 变体词 [{word, note}]
        "consider": True,           # 过滤模式用：False=不再考虑该单词（左树置绿、可隐藏）
        "in_review": False,         # 学习/复习池用：True=已通过「加入到复习」加入复习集合
        "created_at": _now(),
    }


def word_has_definition(word: Dict[str, Any]) -> bool:
    """任意释义非空即为有释义。"""
    for m in word.get("meanings") or []:
        if isinstance(m, dict) and str(m.get("definition", "") or "").strip():
            return True
    return False


def word_is_complete(word: Dict[str, Any]) -> bool:
    """规则 A：有释义且有用户录音路径 → 完整（绿杠，可进复习）。"""
    if not word_has_definition(word):
        return False
    return bool(str(word.get("audio_path", "") or "").strip())


def word_eligible_for_review(word: Dict[str, Any]) -> bool:
    return word_is_complete(word)


def _dedupe_refs(refs: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    seen = set()
    for r in refs:
        if not isinstance(r, dict):
            continue
        term = str(r.get("term", "") or "").strip()
        if not term:
            continue
        low = term.lower()
        if low in seen:
            continue
        seen.add(low)
        out.append(
            {
                "word_id": str(r.get("word_id", "") or "").strip(),
                "term": term[:120],
                "note": str(r.get("note", "") or "").strip()[:240],
            }
        )
    return out


def migrate_word_shape(word: Dict[str, Any]) -> None:
    """兼容旧版词典字段，迁移为学习卡片结构。"""
    word.setdefault("id", new_id("w"))
    word.setdefault("lemma", "")
    word.setdefault("phonetic_uk", "")
    word.setdefault("phonetic_us", "")
    word.setdefault("audio_path", "")
    word.setdefault("notes", "")
    word.setdefault("created_at", _now())
    # 新增字段（P1-P4 扩展）
    word.setdefault("source", "manual")        # 词条来源: manual|ai|crawler
    word.setdefault("tags", [])                 # 标签列表
    word.setdefault("difficulty", 0)           # 难度 0-5
    word.setdefault("custom_definition", False)  # 自定义释义后不爬取覆盖
    word.setdefault("favorited", False)
    word.setdefault("fav_type", "")        # 收藏类型
    word.setdefault("fav_source", "")      # 收藏来源
    word.setdefault("consider", True)      # 过滤模式：是否纳入考虑
    word.setdefault("in_review", False)    # 复习集合：是否已加入复习
    if not isinstance(word.get("review"), dict):
        word["review"] = {
            "interval": 0,
            "repetition": 0,
            "ease_factor": 2.5,
            "next_review": datetime.now().date().isoformat(),
            "last_review": "",
            "review_count": 0,
        }

    # legacy -> meanings
    if not isinstance(word.get("meanings"), list):
        legacy_defs = word.get("definitions") if isinstance(word.get("definitions"), list) else []
        legacy_examples = word.get("examples") if isinstance(word.get("examples"), list) else []
        meanings: List[Dict[str, Any]] = []
        ex_cursor = 0
        for i, d in enumerate(legacy_defs):
            if not isinstance(d, dict):
                continue
            exs: List[Dict[str, Any]] = []
            for _ in range(2):
                if ex_cursor >= len(legacy_examples):
                    break
                ex = legacy_examples[ex_cursor]
                ex_cursor += 1
                if isinstance(ex, dict):
                    exs.append(
                        {
                            "id": new_id("ex"),
                            "en": str(ex.get("en", "") or "").strip(),
                            "zh": str(ex.get("zh", "") or "").strip(),
                            "source": str(ex.get("source", "") or "network").strip() or "network",
                        }
                    )
            meanings.append(
                {
                    "id": new_id("m"),
                    "pos": str(d.get("pos", "") or "").strip(),
                    "definition": str(d.get("text", "") or "").strip(),
                    "frequency_rank": i + 1,
                    "examples": exs,
                }
            )
        word["meanings"] = meanings

    # 规范化例句 source
    for m in word.get("meanings") or []:
        if not isinstance(m, dict):
            continue
        exs = m.get("examples")
        if not isinstance(exs, list):
            m["examples"] = []
            continue
        for ex in exs:
            if isinstance(ex, dict):
                src = str(ex.get("source", "") or "").strip()
                if src not in ("network", "favorite"):
                    ex["source"] = "network"

    # pos summary
    if not str(word.get("pos_summary", "") or "").strip():
        poses: List[str] = []
        for m in word.get("meanings") or []:
            if isinstance(m, dict):
                p = str(m.get("pos", "") or "").strip()
                if p and p not in poses:
                    poses.append(p)
        word["pos_summary"] = " / ".join(poses[:4])

    # refs
    if not isinstance(word.get("synonym_refs"), list):
        syns = word.get("synonyms") if isinstance(word.get("synonyms"), list) else []
        refs: List[Dict[str, Any]] = []
        for s in syns:
            if isinstance(s, dict):
                refs.append({"word_id": "", "term": str(s.get("term", "") or ""), "note": str(s.get("note", "") or "")})
        word["synonym_refs"] = _dedupe_refs(refs)
    else:
        word["synonym_refs"] = _dedupe_refs(word.get("synonym_refs") or [])

    if not isinstance(word.get("confusing_refs"), list):
        word["confusing_refs"] = []
    else:
        word["confusing_refs"] = _dedupe_refs(word.get("confusing_refs") or [])

    if not isinstance(word.get("writing_replacements"), list):
        word["writing_replacements"] = []
    else:
        wr: List[Dict[str, str]] = []
        for it in word.get("writing_replacements") or []:
            if not isinstance(it, dict):
                continue
            frm = str(it.get("from", "") or "").strip()
            to = str(it.get("to", "") or "").strip()
            if not frm or not to:
                continue
            wr.append({"from": frm[:160], "to": to[:160], "note": str(it.get("note", "") or "").strip()[:240]})
        word["writing_replacements"] = wr


def ensure_workspace_shape(d: Dict[str, Any]) -> None:
    d.setdefault("version", 3)
    d.setdefault("current_word_id", "")
    d.setdefault("current_plan_id", "")
    d.setdefault("words", [])
    d.setdefault("plans", [])
    d.setdefault("sentences", [])
    d.setdefault("audio_clips", [])
    # 新增库（P1-P4 扩展）
    d.setdefault("writing_excerpts", [])    # 写作文档（主题+块）
    d.setdefault("spoken_usage", [])        # 口语用法（兼容扁表）
    d.setdefault("spoken_scenes", [])       # 口语二级场景（category → title）
    d.setdefault("daily_plans", [])         # 每日计划
    d.setdefault("practice_logs", [])       # 练习记录
    d.setdefault("phrases", [])             # 短语表
    d.setdefault("sentences_v2", [])        # 例句表（带依赖）
    d.setdefault("wordbook_states", {})     # 单词书「学习状态」：{book_id: {"learning": bool}}
    d.setdefault("word_link_groups", [])    # 单词联系的组：综述
    d.setdefault("word_link_members", [])   # 单词联系的词条：词、说明、组 id
    d.setdefault("today_word_plan", None)   # 今日单词计划（每日计划词汇表），按日期重建
    ensure_cards(d)
    if not isinstance(d["words"], list):
        d["words"] = []
    if not isinstance(d["plans"], list):
        d["plans"] = []
    if not isinstance(d["sentences"], list):
        d["sentences"] = []
    if not isinstance(d["audio_clips"], list):
        d["audio_clips"] = []
    if not isinstance(d.get("writing_excerpts"), list):
        d["writing_excerpts"] = []
    if not isinstance(d.get("spoken_usage"), list):
        d["spoken_usage"] = []
    if not isinstance(d.get("spoken_scenes"), list):
        d["spoken_scenes"] = []
    if not isinstance(d.get("daily_plans"), list):
        d["daily_plans"] = []
    if not isinstance(d.get("practice_logs"), list):
        d["practice_logs"] = []
    if not isinstance(d.get("phrases"), list):
        d["phrases"] = []
    if not isinstance(d.get("sentences_v2"), list):
        d["sentences_v2"] = []
    words = d["words"] if isinstance(d["words"], list) else []
    normalized_words: List[Dict[str, Any]] = []
    for w in words:
        if not isinstance(w, dict):
            continue
        migrate_word_shape(w)
        normalized_words.append(w)
    d["words"] = normalized_words

    # 写作 / 口语迁移
    excerpts = []
    for e in d.get("writing_excerpts") or []:
        if isinstance(e, dict):
            migrate_writing_excerpt(e)
            excerpts.append(e)
    d["writing_excerpts"] = excerpts

    usages = []
    for s in d.get("spoken_usage") or []:
        if isinstance(s, dict):
            migrate_spoken_usage(s)
            usages.append(s)
    d["spoken_usage"] = usages
    _ensure_spoken_scenes_from_usage(d)

    scenes = []
    for sc in d.get("spoken_scenes") or []:
        if isinstance(sc, dict):
            migrate_spoken_scene(sc)
            scenes.append(sc)
    d["spoken_scenes"] = scenes
    _ensure_speaking_from_scenes(d)
    _ensure_reading(d)
    migrate_all_starred_examples(d)
    d.setdefault("daily_plan_config", {})
    try:
        from app.apps.english_learning.widgets.daily_plan_view import ensure_daily_plan_shape

        ensure_daily_plan_shape(d)
    except Exception:  # noqa: BLE001
        pass
    from app.apps.english_learning.word_links import ensure_word_links

    ensure_word_links(d)
    d["version"] = 5


def migrate_all_starred_examples(ws: Dict[str, Any]) -> None:
    """将 words/phrases 上遗留的内联 starred_examples 迁入 sentences_v2。"""
    sv2 = ws.get("sentences_v2")
    if not isinstance(sv2, list):
        sv2 = []
        ws["sentences_v2"] = sv2
    for w in ws.get("words") or []:
        if isinstance(w, dict):
            get_starred_examples(w, sv2)
    for p in ws.get("phrases") or []:
        if isinstance(p, dict):
            get_starred_examples(p, sv2)


# ---------------------------------------------------------------------------
# 写作（主题 + 可插入块）
# ---------------------------------------------------------------------------

WRITING_THEMES = (
    "科技类",
    "社会发展类",
    "健康类",
    "政府建议类",
    "教育类",
    "环境类",
    "文化类",
    "其他",
)


def default_writing_block(block_type: str) -> Dict[str, Any]:
    """type: words | sentences | draft"""
    t = str(block_type or "words").strip() or "words"
    base: Dict[str, Any] = {"id": new_id("wb"), "type": t, "order": 0}
    if t == "words":
        base["pos_groups"] = {"名词": [], "动词": [], "形容词": [], "其他": []}
        base["search_cache"] = None
    elif t == "sentences":
        base["items"] = []  # [{id, en, zh, note}]
    else:  # draft
        base["title"] = ""
        base["analysis"] = ""  # 题目解析
        base["outline"] = ""   # 思路
        base["essays"] = []    # [{id, content, submitted_at, original, ai_feedback, score}]
    return base


def default_writing_excerpt(
    en: str = "",
    zh: str = "",
    source: str = "",
    tags: Optional[List[str]] = None,
    *,
    theme: str = "其他",
    title: str = "",
) -> Dict[str, Any]:
    body = str(en or "").strip()
    return {
        "id": new_id("we"),
        "title": str(title or "").strip() or (body[:40] if body else "未命名写作"),
        "theme": theme if theme in WRITING_THEMES else "其他",
        "body": body,  # 无框主文本区
        "en": body,    # 兼容旧字段
        "zh": str(zh or "").strip(),
        "source": str(source or "").strip(),
        "tags": tags or [],
        "linked_words": [],
        "blocks": [],  # 插入的单词/句子/文稿 Tab
        "created_at": _now(),
    }


def migrate_writing_excerpt(item: Dict[str, Any]) -> None:
    item.setdefault("id", new_id("we"))
    item.setdefault("theme", "其他")
    if item.get("theme") not in WRITING_THEMES:
        item["theme"] = "其他"
    item.setdefault("title", "")
    item.setdefault("body", "")
    item.setdefault("en", "")
    item.setdefault("zh", "")
    item.setdefault("source", "")
    item.setdefault("tags", [])
    item.setdefault("linked_words", [])
    item.setdefault("blocks", [])
    item.setdefault("created_at", _now())
    if not str(item.get("body", "") or "").strip() and str(item.get("en", "") or "").strip():
        item["body"] = str(item.get("en", "") or "")
    if not str(item.get("title", "") or "").strip():
        body = str(item.get("body", "") or item.get("en", "") or "").strip()
        item["title"] = body[:40] if body else "未命名写作"
    if not isinstance(item.get("blocks"), list):
        item["blocks"] = []
    else:
        for b in item["blocks"]:
            if not isinstance(b, dict):
                continue
            b.setdefault("id", new_id("wb"))
            b.setdefault("type", "words")
            b.setdefault("order", 0)
            t = b.get("type")
            if t == "words":
                b.setdefault("pos_groups", {"名词": [], "动词": [], "形容词": [], "其他": []})
            elif t == "sentences":
                b.setdefault("items", [])
            elif t == "draft":
                b.setdefault("title", "")
                b.setdefault("analysis", "")
                b.setdefault("outline", "")
                b.setdefault("essays", [])


# ---------------------------------------------------------------------------
# 口语用法（二级场景）
# ---------------------------------------------------------------------------

SPOKEN_CATEGORIES = (
    "情绪",
    "旅游",
    "学习生活",
    "工作职场",
    "社交娱乐",
    "其他",
)


def default_spoken_usage(
    en: str,
    scenario: str = "",
    function: str = "",
    *,
    category: str = "其他",
) -> Dict[str, Any]:
    return {
        "id": new_id("su"),
        "en": str(en or "").strip(),
        "zh": "",
        "category": category if category in SPOKEN_CATEGORIES else "其他",
        "scenario": str(scenario or "").strip(),
        "function": str(function or "").strip(),
        "body": "",  # 无框补充说明
        "linked_words": [],
        "blocks": [],
        "audio_path": "",
        "created_at": _now(),
    }


def migrate_spoken_usage(item: Dict[str, Any]) -> None:
    item.setdefault("id", new_id("su"))
    item.setdefault("en", "")
    item.setdefault("zh", "")
    item.setdefault("scenario", "")
    item.setdefault("function", "")
    item.setdefault("body", "")
    item.setdefault("linked_words", [])
    item.setdefault("blocks", [])
    item.setdefault("audio_path", "")
    item.setdefault("created_at", _now())
    item.setdefault("category", "其他")
    if item.get("category") not in SPOKEN_CATEGORIES:
        # 启发式：将旧 scenario 推断为二级，category 默认其他
        item["category"] = "其他"


def default_spoken_scene(category: str, title: str) -> Dict[str, Any]:
    return {
        "id": new_id("ss"),
        "category": category if category in SPOKEN_CATEGORIES else "其他",
        "title": str(title or "").strip() or "未命名场景",
        "body": "",
        "blocks": [],
        "usage_ids": [],
        "created_at": _now(),
    }


def migrate_spoken_scene(item: Dict[str, Any]) -> None:
    item.setdefault("id", new_id("ss"))
    item.setdefault("category", "其他")
    if item.get("category") not in SPOKEN_CATEGORIES:
        item["category"] = "其他"
    item.setdefault("title", "未命名场景")
    item.setdefault("body", "")
    item.setdefault("blocks", [])
    item.setdefault("usage_ids", [])
    item.setdefault("created_at", _now())


def _ensure_spoken_scenes_from_usage(d: Dict[str, Any]) -> None:
    """若尚无场景，按 category+scenario 从旧用法生成。"""
    scenes = d.get("spoken_scenes")
    if isinstance(scenes, list) and scenes:
        return
    usages = [u for u in (d.get("spoken_usage") or []) if isinstance(u, dict)]
    if not usages:
        d["spoken_scenes"] = []
        return
    grouped: Dict[str, Dict[str, Any]] = {}
    for u in usages:
        cat = str(u.get("category", "") or "其他")
        sc = str(u.get("scenario", "") or "通用").strip() or "通用"
        key = f"{cat}::{sc}"
        if key not in grouped:
            scene = default_spoken_scene(cat, sc)
            grouped[key] = scene
        grouped[key]["usage_ids"].append(str(u.get("id", "")))
    d["spoken_scenes"] = list(grouped.values())


def find_spoken_scene(scenes: List[Dict[str, Any]], scene_id: str) -> Optional[Dict[str, Any]]:
    for s in scenes:
        if isinstance(s, dict) and str(s.get("id")) == scene_id:
            return s
    return None



# ---------------------------------------------------------------------------
# 口语（场景树 collections + 口语题卡）
# ---------------------------------------------------------------------------
# 口语与写作最大不同：节点不是「一道题」，而是「大场景 / 用法」。
# 一级节点 = 大场景（如：经历描述）；二级节点 = 具体场景（如：学生时代）。
# 规范：一级节点不创建题目；口语题卡（speak_question）只能在二级节点里创建，
#       以 inline-block 形式插入二级节点文章（见 block_flow.SpeakingQuestionBlock）。
# 口语题卡全局汇总到「口语题库」(collect_all_speaking_questions)，按一/二级标注。

SPOKEN_QUESTION_TYPES = {
    "basic": "基础问答（如：你现在工作还是上学？）",
    "long": "长回答（2 分钟独白，如：最难忘的经历）",
    "scene": "场景题目（先设场景，再追多问）",
    "dialogue": "实景对话（AI 扮演角色，自由对练）",
}

SPOKEN_RELATIONSHIPS = (
    "亲密朋友", "一般朋友", "师生", "父母子女", "同事", "陌生人",
)


def _default_speaking_app() -> Dict[str, Any]:
    return {
        "home": {
            "title": "口语",
            "free_title": "",
            "free_text": "",
            "blocks": [],
        },
        "collections": [],   # 一级节点（大场景）：每个含 title/body/blocks/children
        "exams": [],         # 测试记录（引擎阶段填充）
    }


def _ensure_speaking(ws: Dict[str, Any]) -> Dict[str, Any]:
    ws.setdefault("speaking", _default_speaking_app())
    s = ws["speaking"]
    s.setdefault("home", {"title": "口语", "free_title": "", "free_text": "", "blocks": []})
    s.setdefault("collections", [])
    s.setdefault("exams", [])
    return s


def default_speaking_node(title: str = "未命名场景", is_top: bool = True) -> Dict[str, Any]:
    return {
        "id": new_id("sp" if is_top else "sc"),
        "title": (title or "未命名场景").strip(),
        "body": "",
        "blocks": [],
        "children": [] if is_top else None,  # 仅一级节点有 children
    }


def default_speaking_question(title: str = "未命口语题",
                            q_type: str = "basic") -> Dict[str, Any]:
    q_type = q_type if q_type in SPOKEN_QUESTION_TYPES else "basic"
    return {
        "id": new_id("sq"),
        "type": "speak_question",
        "title": (title or "未命口语题").strip(),
        "q_type": q_type,
        "scenario": "",      # 场景描述（scene/dialogue 使用）
        "prompt": "",        # 题干文本（仅 long 类型展示；basic/scene/dialogue 由考官口述，不给文本）
        "relationship": "一般朋友",  # dialogue 角色关系
        "max_rounds": 20,    # dialogue 上下文上限（约 2000 词）
        "recordings": [],    # 往期录音 [{id,path,duration,created_at,transcript}]
        "created_at": _now(),
    }


def default_speaking_recording(path: str = "", duration: int = 0) -> Dict[str, Any]:
    return {
        "id": new_id("rec"),
        "path": path,
        "duration": int(duration or 0),
        "created_at": _now(),
        "transcript": "",
    }


def _ensure_speaking_from_scenes(d: Dict[str, Any]) -> None:
    """首次迁移：把旧 spoken_scenes（扁平，含 category）转为 speaking.collections。"""
    sp = d.get("speaking")
    if isinstance(sp, dict) and sp.get("collections"):
        return
    scenes = [s for s in (d.get("spoken_scenes") or []) if isinstance(s, dict)]
    _ensure_speaking(d)
    if not scenes:
        return
    by_cat: Dict[str, List[Dict[str, Any]]] = {}
    for sc in scenes:
        cat = str(sc.get("category", "") or "其他")
        by_cat.setdefault(cat, []).append(sc)
    collections: List[Dict[str, Any]] = []
    for cat, kids in by_cat.items():
        top = default_speaking_node(cat, is_top=True)
        for sc in kids:
            child = default_speaking_node(str(sc.get("title", "") or "未命名"), is_top=False)
            child["body"] = str(sc.get("body", "") or "")
            old_blocks = sc.get("blocks")
            if isinstance(old_blocks, list):
                child["blocks"] = [b for b in old_blocks if isinstance(b, dict)]
            top.setdefault("children", []).append(child)
        collections.append(top)
    d["speaking"]["collections"] = collections


# ---------------------------------------------------------------------------
# 阅读 / 听力（阅读/听力 应用）
# ---------------------------------------------------------------------------

def _merge_listening_sources(current: Any) -> List[Dict[str, Any]]:
    """补上新的听力订阅，并保留用户关掉的开关。"""
    from app.common.acquisition.defaults import listening_workspace_sources

    saved = current if isinstance(current, list) else []
    by_id = {
        str(row.get("id")): row
        for row in saved
        if isinstance(row, dict) and str(row.get("id") or "")
    }
    merged: List[Dict[str, Any]] = []
    for src in listening_workspace_sources():
        old = by_id.get(str(src.get("id")))
        row = dict(src)
        if isinstance(old, dict):
            row["enabled"] = bool(old.get("enabled", True))
        merged.append(row)
    return merged


def _default_news_sources() -> List[Dict[str, Any]]:
    """默认新闻 RSS 源 — 来自 acquisition registry（english_learning 分类）。"""
    from app.common.acquisition.defaults import english_learning_workspace_sources

    return english_learning_workspace_sources()


def _ensure_reading(ws: Dict[str, Any]) -> Dict[str, Any]:
    """阅读/听力模块数据结构（持久化于 workspace 的 reading 键）。

    结构：
      history_read   : 阅读历史 [ {id,kind,ref_id,title,url,author,char_offset,total_chars,chapter,cover,mode,at} ]
      history_listen : 听力历史（同结构，mode="listen"）
      recommendations: {news:[], novel:[], topic:[]}  推荐流（本地规则生成）
      novels         : 用户导入/收藏的本地小说 [ {id,title,author,text,char_offset,total_chars,added_at} ]
      news_sources   : 启用的新闻源 [ {id,name,url,category,enabled} ]
      topic_sources  : 专题文章白名单域名 [ {name,domain,category,enabled} ]
    """
    r = ws.setdefault("reading", {})
    if not isinstance(r, dict):
        r = {}
        ws["reading"] = r
    r.setdefault("history_read", [])
    r.setdefault("history_listen", [])
    r.setdefault("recommendations", {"news": [], "novel": [], "topic": []})
    r.setdefault("novels", [])
    r.setdefault("news_sources", _default_news_sources())
    # 一次性：workspace news_sources → subscriptions.json registry，再回读 english_learning 源
    try:
        from app.common.acquisition.registry import FeedRegistry

        reg = FeedRegistry()
        _ns = r.get("news_sources")
        if not isinstance(_ns, list):
            _ns = _default_news_sources()
        # 兼容性迁移：历史 BBC/VOA/Guardian 等不可直连源 → registry 默认 english 源
        _stale_ids = {"bbc", "voa_le", "guardian_world"}
        if any(isinstance(s, dict) and str(s.get("id")) in _stale_ids for s in _ns):
            _ns = _default_news_sources()
        r["news_sources"] = reg.migrate_workspace_news_sources(_ns)
    except Exception:
        pass
    # 兜底：仍为空时用内置默认
    if not r.get("news_sources"):
        r["news_sources"] = _default_news_sources()
    r.setdefault("topic_sources", [])
    r["listening_sources"] = _merge_listening_sources(r.get("listening_sources"))
    if not isinstance(r.get("listening_items"), list):
        r["listening_items"] = []
    if not isinstance(r.get("history_read"), list):
        r["history_read"] = []
    if not isinstance(r.get("history_listen"), list):
        r["history_listen"] = []
    if not isinstance(r.get("recommendations"), dict):
        r["recommendations"] = {"news": [], "novel": [], "topic": []}
    if not isinstance(r.get("novels"), list):
        r["novels"] = []
    if not isinstance(r.get("news_sources"), list):
        r["news_sources"] = _default_news_sources()
    return r


def reading_record(ws: Dict[str, Any], mode: str, kind: str, item: Dict[str, Any]) -> Dict[str, Any]:
    """向阅读/听力历史追加一条记录（同 ref_id 去重，最新在最前）。

    mode: "read" | "listen"（阅读/听力两套记录独立维护）
    kind: "news" | "novel" | "topic"（资料类型，决定在哪个专区显示）
    item: 至少含 title/url；可选 author/char_offset/total_chars/ref_id/chapter/cover
          - char_offset: 当前阅读 cursor 位置（字符偏移）
          - chapter    : 当前章节序号（小说）
          - cover      : 封面图片地址（URL 或本地路径）
    """
    r = _ensure_reading(ws)
    key = "history_listen" if str(mode) == "listen" else "history_read"
    hist = r.setdefault(key, [])
    ch = item.get("chapter")
    cov = item.get("cover")
    rec = {
        "id": new_id("rd"),
        "kind": str(kind or "unknown"),
        "ref_id": str(item.get("ref_id") or item.get("url") or item.get("id") or ""),
        "title": str(item.get("title") or ""),
        "url": str(item.get("url") or ""),
        "author": str(item.get("author") or ""),
        "char_offset": int(item.get("char_offset", 0) or 0),
        "total_chars": int(item.get("total_chars", 0) or 0),
        "chapter": int(ch) if isinstance(ch, (int, float)) else (str(ch) if ch is not None else None),
        "cover": str(cov) if cov else "",
        "mode": "listen" if str(mode) == "listen" else "read",
        "at": _now(),
    }
    # 同 ref_id 去重，避免重复堆积
    ref = rec["ref_id"]
    hist[:] = [h for h in hist if isinstance(h, dict) and str(h.get("ref_id", "")) != ref]
    hist.insert(0, rec)
    r[key] = hist[:50]  # 保留最近 50 条
    return rec


def find_novel(novels: List[Dict[str, Any]], novel_id: str) -> Optional[Dict[str, Any]]:
    for n in novels:
        if isinstance(n, dict) and str(n.get("id")) == novel_id:
            return n
    return None


def collect_all_speaking_questions(ws: Dict[str, Any]) -> List[Dict[str, Any]]:
    """口语题库：遍历 speaking.collections（一级+二级）中的口语题。

    - 编辑器内插入的 ``speak_question`` 块（node["blocks"]）；
    - 「题目卡片」面板存储的 ``node["questions"]``（二级场景常见，均为已收录口语题）。

    每项为：{"card", "top_title", "top_id", "child_title", "child_id"}
    —— 便于题库页按「一级 · 二级」分组展示。
    """
    out: List[Dict[str, Any]] = []
    seen: set = set()
    s = ws.get("speaking") or {}

    def _add(card: Dict[str, Any]) -> None:
        cid = str(card.get("id", "") or id(card))
        if cid in seen:
            return
        seen.add(cid)
        c = dict(card)
        c.setdefault("type", "speak_question")
        # 统一标题字段，便于列表展示（题目卡片存 text，题块存 title）
        c["title"] = c.get("title") or c.get("text") or c.get("prompt") or ""
        out.append({
            "card": c,
            "top_title": top_title,
            "top_id": top_id,
            "child_title": child_title,
            "child_id": child_id,
        })

    for node in (s.get("collections") or []):
        if not isinstance(node, dict):
            continue
        top_title = str(node.get("title", "") or "口语")
        top_id = str(node.get("id", ""))
        for n in ([node] + list(node.get("children") or [])):
            if not isinstance(n, dict):
                continue
            child_title = str(n.get("title", "") or "二级")
            child_id = str(n.get("id", ""))

            # 1) 编辑器内插入的口语题块
            for b in (n.get("blocks") or []):
                if isinstance(b, dict) and b.get("type") == "speak_question":
                    _add(b)
            # 2) 「题目卡片」面板存储的已收录口语题
            for q in (n.get("questions") or []):
                if isinstance(q, dict):
                    _add(q)
    return out


def _collect_from_speaking_collections(ws: Dict[str, Any], card_type: str) -> List[Dict[str, Any]]:
    """从口语 collections 树（一级→二级）收集指定类型卡片，深度优先。"""
    out: List[Dict[str, Any]] = []
    s = ws.get("speaking") or {}
    for node in (s.get("collections") or []):
        if not isinstance(node, dict):
            continue
        for n in ([node] + list(node.get("children") or [])):
            if not isinstance(n, dict):
                continue
            for b in (n.get("blocks") or []):
                if not isinstance(b, dict):
                    continue
                if b.get("type") == card_type:
                    out.append({"card": b, "source_label": str(node.get("title", "") or "口语"),
                               "source_id": str(node.get("id", "")), "source_kind": "spoken"})
                elif b.get("type") == "card_block":
                    for c in (b.get("cards") or []):
                        if not isinstance(c, dict):
                            continue
                        t = c.get("type")
                        ok = (
                            (card_type == "word_card" and t in ("word", "word_card")) or
                            (card_type == "sentence_card" and t in ("sentence", "sentence_card")) or
                            (card_type == "knowledge_card" and t in ("knowledge", "knowledge_card"))
                        )
                        if ok:
                            out.append({"card": c, "source_label": str(node.get("title", "") or "口语"),
                                       "source_id": str(node.get("id", "")), "source_kind": "spoken"})
    return out


# ---------------------------------------------------------------------------
# 查找辅助
# ---------------------------------------------------------------------------

def find_writing_excerpt(excerpts: List[Dict[str, Any]], excerpt_id: str) -> Optional[Dict[str, Any]]:
    for e in excerpts:
        if isinstance(e, dict) and str(e.get("id")) == excerpt_id:
            return e
    return None


def find_spoken_usage(items: List[Dict[str, Any]], item_id: str) -> Optional[Dict[str, Any]]:
    for s in items:
        if isinstance(s, dict) and str(s.get("id")) == item_id:
            return s
    return None


def find_sentence(sentences: List[Dict[str, Any]], sentence_id: str) -> Optional[Dict[str, Any]]:
    for s in sentences:
        if isinstance(s, dict) and str(s.get("id")) == sentence_id:
            return s
    return None


# ---------------------------------------------------------------------------
# 短语（Phrase）
# ---------------------------------------------------------------------------

def default_phrase_shell(text: str, dependency: str = "") -> Dict[str, Any]:
    """新建短语记录。"""
    return {
        "id": new_id("ph"),
        "text": text.strip()[:200],
        "dependency": dependency.strip()[:120],  # 依赖词（如 give up 依赖 give）
        "phonetic_uk": "",
        "phonetic_us": "",
        "meanings": [],
        "audio_path": "",
        "notes": "",
        "starred_example_ids": [],  # 关联到 sentences_v2 的例句 ID 列表
        "custom_content": "",    # 全自定义内容（有内容才展示）
        "variant_words": [],     # 变体词 [{word, note}]
        "synonym_refs": [],
        "confusing_refs": [],
        "favorited": False,
        "created_at": _now(),
    }


def find_phrase(phrases: List[Dict[str, Any]], phrase_id: str) -> Optional[Dict[str, Any]]:
    for p in phrases:
        if isinstance(p, dict) and str(p.get("id")) == phrase_id:
            return p
    return None


def find_phrase_by_text(phrases: List[Dict[str, Any]], text: str) -> Optional[Dict[str, Any]]:
    t = text.strip().lower()
    if not t:
        return None
    for p in phrases:
        if isinstance(p, dict) and str(p.get("text", "")).strip().lower() == t:
            return p
    return None


def phrase_dependencies(phrases: List[Dict[str, Any]]) -> List[str]:
    """收集所有短语的依赖词，排序去重。"""
    deps: List[str] = []
    seen = set()
    for p in phrases:
        if not isinstance(p, dict):
            continue
        d = str(p.get("dependency", "") or "").strip()
        if d and d.lower() not in seen:
            seen.add(d.lower())
            deps.append(d)
    deps.sort(key=lambda x: x.lower())
    return deps


def phrases_for_dependency(phrases: List[Dict[str, Any]], dependency: str) -> List[Dict[str, Any]]:
    """获取某个依赖词下的所有短语。"""
    dep = dependency.strip().lower()
    out: List[Dict[str, Any]] = []
    for p in phrases:
        if not isinstance(p, dict):
            continue
        if str(p.get("dependency", "") or "").strip().lower() == dep:
            out.append(p)
    return out


# ---------------------------------------------------------------------------
# 例句 v2（SentenceEntry）
# ---------------------------------------------------------------------------

def default_sentence_entry(en: str = "", dependency: str = "") -> Dict[str, Any]:
    """新建例句记录。"""
    return {
        "id": new_id("se"),
        "en": en.strip(),
        "zh": "",
        "dependency": dependency.strip()[:200],  # 依赖词汇/短语
        "audio_path": "",
        "notes": "",
        "created_at": _now(),
    }


def find_sentence_entry(sentences: List[Dict[str, Any]], sid: str) -> Optional[Dict[str, Any]]:
    for s in sentences:
        if isinstance(s, dict) and str(s.get("id")) == sid:
            return s
    return None


def sentence_display_text(entry: Dict[str, Any]) -> str:
    """sentences_v2 权威字段为 en；兼容旧 sentence 键。"""
    if not isinstance(entry, dict):
        return ""
    return str(entry.get("en") or entry.get("sentence") or "").strip()


def sentence_dependencies(sentences: List[Dict[str, Any]]) -> List[str]:
    """收集所有例句的依赖词，排序去重。"""
    deps: List[str] = []
    seen = set()
    for s in sentences:
        if not isinstance(s, dict):
            continue
        d = str(s.get("dependency", "") or "").strip()
        if d and d.lower() not in seen:
            seen.add(d.lower())
            deps.append(d)
    deps.sort(key=lambda x: x.lower())
    return deps


def sentences_for_dependency(sentences: List[Dict[str, Any]], dependency: str) -> List[Dict[str, Any]]:
    """获取某个依赖词下的所有例句。"""
    dep = dependency.strip().lower()
    out: List[Dict[str, Any]] = []
    for s in sentences:
        if not isinstance(s, dict):
            continue
        if str(s.get("dependency", "") or "").strip().lower() == dep:
            out.append(s)
    return out


# ---------------------------------------------------------------------------
# 例句关联（starred_example_ids → sentences_v2）
# ---------------------------------------------------------------------------

def get_starred_examples(
    item: Dict[str, Any],
    sentences_v2: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    从 item（单词或短语）的 starred_example_ids 中解析出完整例句列表。

    同时兼容旧格式：如果 item 有 starred_examples 列表（内联例句），
    则将其迁移到 sentences_v2 并替换为 ID 引用。
    """
    # 兼容旧格式：内联 starred_examples
    inline = item.get("starred_examples")
    if isinstance(inline, list) and inline:
        # 迁移到 sentences_v2
        ids: List[str] = []
        for ex in inline:
            if not isinstance(ex, dict):
                continue
            en = str(ex.get("en", "")).strip()
            if not en:
                continue
            # 检查是否已存在
            existing = None
            for s in sentences_v2:
                if isinstance(s, dict) and str(s.get("en", "")).strip().lower() == en.lower():
                    existing = s
                    break
            if existing:
                ids.append(str(existing["id"]))
            else:
                ns = default_sentence_entry(en)
                ns["zh"] = str(ex.get("zh", "")).strip()
                ns["dependency"] = str(item.get("lemma", "") or item.get("text", ""))
                sentences_v2.append(ns)
                ids.append(str(ns["id"]))
        item["starred_example_ids"] = ids
        del item["starred_examples"]
        return [s for s in sentences_v2 if isinstance(s, dict) and str(s.get("id")) in set(ids)]

    # 正常路径：通过 ID 引用查找
    ids = item.get("starred_example_ids") or []
    if not isinstance(ids, list):
        return []
    id_set = set(str(x) for x in ids)
    out: List[Dict[str, Any]] = []
    for s in sentences_v2:
        if isinstance(s, dict) and str(s.get("id")) in id_set:
            out.append(s)
    return out


def add_starred_example(
    item: Dict[str, Any],
    sentences_v2: List[Dict[str, Any]],
    en: str,
    zh: str = "",
    dependency: str = "",
) -> Dict[str, Any]:
    """
    将一条例句添加到 item（单词或短语）的精选例句中。

    如果 dependency 不为空且在当前单词/短语库中不存在，则自动创建。

    Args:
        item: 单词或短语 dict
        sentences_v2: 全局例句表
        en: 英文例句
        zh: 中文翻译
        dependency: 依赖词汇/短语（可为空）

    Returns:
        新创建的例句 dict
    """
    en = en.strip()
    if not en:
        return {}

    # 创建例句
    ns = default_sentence_entry(en, dependency=dependency)
    ns["zh"] = zh.strip()
    sentences_v2.append(ns)

    # 关联到 item
    ids = item.setdefault("starred_example_ids", [])
    if not isinstance(ids, list):
        ids = []
        item["starred_example_ids"] = ids
    ids.append(str(ns["id"]))

    return ns


def ensure_dependency_exists(
    ws: Dict[str, Any],
    dependency: str,
) -> Optional[Dict[str, Any]]:
    """
    确保依赖词/短语在库中存在。如果不存在则自动创建。

    Returns:
        创建或找到的单词/短语 dict，如果 dependency 为空则返回 None
    """
    dep = dependency.strip()
    if not dep:
        return None

    # 先查单词库
    existing_word = find_word_by_lemma(ws.get("words") or [], dep)
    if existing_word:
        return existing_word

    # 再查短语库
    existing_phrase = find_phrase_by_text(ws.get("phrases") or [], dep)
    if existing_phrase:
        return existing_phrase

    # 都不存在：根据词元数判定是单词还是短语，自动创建
    from app.apps.english_learning.unified_lookup import classify_query, QueryKind
    kind = classify_query(dep)
    if kind == QueryKind.PHRASE:
        np = default_phrase_shell(dep)
        np["favorited"] = True
        np["source"] = "auto_created"
        ws.setdefault("phrases", []).append(np)
        return np
    else:
        nw = default_word_shell(dep)
        nw["favorited"] = True
        nw["source"] = "auto_created"
        ws.setdefault("words", []).append(nw)
        return nw


# ---------------------------------------------------------------------------
# 通用组件：单词卡 / 句子卡 / 知识卡 + 卡片容器（block）
# ---------------------------------------------------------------------------
# 设计要点（对应需求「六、通用组件」）：
# - 任意卡片（无论在写作文集、口语场景还是首页）都在全局主表留有引用；
#   collect_all_*_cards 按「主页优先 + 试题深度优先」遍历，供汇总页排序展示。
# - 卡片数据自包含（title / entries / 响应式 columns / 隐藏释义）；
#   卡片可置于 CardBlock 容器内横向排列，或直接作为文档 block 存在。

def ensure_cards(ws: Dict[str, Any]) -> None:
    for k in ("word_cards", "sentence_cards", "knowledge_items"):
        if not isinstance(ws.get(k), list):
            ws[k] = []


def default_word_card(title: str = "未命名") -> Dict[str, Any]:
    return {
        "id": new_id("wc"),
        "type": "word",
        "title": title,
        "columns": 1,            # 1 / 2 / 3 响应式列
        "hide_definition": False,
        "entries": [],           # [{"id","word","definition"}]
    }


def default_sentence_card(title: str = "未命名") -> Dict[str, Any]:
    return {
        "id": new_id("sc"),
        "type": "sentence",
        "title": title,
        "columns": 1,
        "hide_definition": False,
        "entries": [],           # [{"id","word","definition"}]  word=英文句, definition=中文
    }


def default_knowledge_card(title: str = "未命名") -> Dict[str, Any]:
    return {
        "id": new_id("kc"),
        "type": "knowledge",
        "title": title,
        "columns": 1,
        "qa": [],                # [{"id","question","answer"}]
        "qa_mode": "edit",
    }


def default_card_block(layout: str = "default") -> Dict[str, Any]:
    """卡片容器：横向排列子卡片；layout ∈ default | space-between | center。"""
    return {
        "id": new_id("cb"),
        "type": "card_block",
        "layout": layout,
        "cards": [],             # 子卡片 dict 列表（word/sentence/knowledge）
    }


def _card_entry_id() -> str:
    return new_id("ce")


def _card_qa_id() -> str:
    return new_id("kq")


def find_card(cards: List[Dict[str, Any]], card_id: str) -> Optional[Dict[str, Any]]:
    for c in cards:
        if isinstance(c, dict) and str(c.get("id")) == card_id:
            return c
    return None


def add_card_word_to_wordbook(ws: Dict[str, Any], lemma: str) -> Dict[str, Any]:
    """卡片内单词加入单词表（对应需求：每一行左侧加号）。

    若本地已存在该词 → 返回 {"added": False, "word_id": <id>, "exists": True}
    否则创建收藏词并返回 {"added": True, "word_id": <id>, "exists": False}
    """
    lemma = str(lemma or "").strip()
    out = {"added": False, "word_id": "", "exists": False}
    if not lemma:
        return out
    existing = find_word_by_lemma(ws.get("words") or [], lemma)
    if existing:
        out["exists"] = True
        out["word_id"] = str(existing.get("id", ""))
        return out
    nw = default_word_shell(lemma)
    nw["favorited"] = True
    nw["fav_source"] = "search"
    nw["fav_type"] = "yellow"
    ws.setdefault("words", []).append(nw)
    out["added"] = True
    out["word_id"] = str(nw.get("id", ""))
    return out


def _collect_from_writing_collections(ws: Dict[str, Any], card_type: str) -> List[Dict[str, Any]]:
    """从写作文集 collections 树（一级→二级）收集指定类型卡片，深度优先。"""
    out: List[Dict[str, Any]] = []
    w = ws.get("writing") or {}
    for node in (w.get("collections") or []):
        if not isinstance(node, dict):
            continue
        for n in ([node] + list(node.get("children") or [])):
            if not isinstance(n, dict):
                continue
            for b in (n.get("blocks") or []):
                if not isinstance(b, dict):
                    continue
                if b.get("type") == card_type:
                    out.append({"card": b, "source_label": str(node.get("title", "") or "写作文集"),
                               "source_id": str(node.get("id", "")), "source_kind": "writing"})
                elif b.get("type") == "card_block":
                    for c in (b.get("cards") or []):
                        if isinstance(c, dict) and c.get("type") == card_type:
                            out.append({"card": c, "source_label": str(node.get("title", "") or "写作文集"),
                                       "source_id": str(node.get("id", "")), "source_kind": "writing"})
    return out


def collect_all_word_cards(ws: Dict[str, Any]) -> List[Dict[str, Any]]:
    """全局主表索引：返回所有单词卡（带来源标注），主页优先 + 深度优先。

    每项：{"card": <card dict>, "source_label": str, "source_id": str,
           "source_kind": "home" | "writing" | "spoken"}
    """
    out: List[Dict[str, Any]] = []
    # 1) 首页（顶层）单词卡
    for c in (ws.get("word_cards") or []):
        if isinstance(c, dict) and c.get("type") in ("word", "word_card"):
            out.append({"card": c, "source_label": "写作首页", "source_id": str(c.get("id", "")), "source_kind": "home"})
    # 2) 写作文集（深度优先）
    for ex in (ws.get("writing_excerpts") or []):
        if not isinstance(ex, dict):
            continue
        for b in (ex.get("blocks") or []):
            if not isinstance(b, dict):
                continue
            if b.get("type") == "word_card":
                out.append({"card": b, "source_label": str(ex.get("title", "") or "写作文集"),
                           "source_id": str(ex.get("id", "")), "source_kind": "writing"})
            elif b.get("type") == "card_block":
                for c in (b.get("cards") or []):
                    if isinstance(c, dict) and c.get("type") in ("word", "word_card"):
                        out.append({"card": c, "source_label": str(ex.get("title", "") or "写作文集"),
                                   "source_id": str(ex.get("id", "")), "source_kind": "writing"})
    # 2.5) 写作文集 collections 树（深度优先，主页之后、口语之前）
    out.extend(_collect_from_writing_collections(ws, "word_card"))

    # 3) 口语场景（深度优先，speaking.collections 树）
    out.extend(_collect_from_speaking_collections(ws, "word_card"))
    return out


def collect_all_sentence_cards(ws: Dict[str, Any]) -> List[Dict[str, Any]]:
    """全局主表索引：所有句子卡（主页优先 + 深度优先）。"""
    out: List[Dict[str, Any]] = []
    for c in (ws.get("sentence_cards") or []):
        if isinstance(c, dict) and c.get("type") in ("sentence", "sentence_card"):
            out.append({"card": c, "source_label": "口语首页", "source_id": str(c.get("id", "")), "source_kind": "home"})
    for ex in (ws.get("writing_excerpts") or []):
        if not isinstance(ex, dict):
            continue
        for b in (ex.get("blocks") or []):
            if not isinstance(b, dict):
                continue
            if b.get("type") == "sentence_card":
                out.append({"card": b, "source_label": str(ex.get("title", "") or "写作文集"),
                           "source_id": str(ex.get("id", "")), "source_kind": "writing"})
            elif b.get("type") == "card_block":
                for c in (b.get("cards") or []):
                    if isinstance(c, dict) and c.get("type") in ("sentence", "sentence_card"):
                        out.append({"card": c, "source_label": str(ex.get("title", "") or "写作文集"),
                                   "source_id": str(ex.get("id", "")), "source_kind": "writing"})
    # 写作文集 collections 树（深度优先，主页之后、口语之前）
    out.extend(_collect_from_writing_collections(ws, "sentence_card"))

    out.extend(_collect_from_speaking_collections(ws, "sentence_card"))
    return out


def collect_all_knowledge(ws: Dict[str, Any]) -> List[Dict[str, Any]]:
    """全局主表索引：所有知识卡（QA，主页优先 + 深度优先）。"""
    out: List[Dict[str, Any]] = []
    for c in (ws.get("knowledge_items") or []):
        if isinstance(c, dict) and c.get("type") in ("knowledge", "knowledge_card"):
            out.append({"card": c, "source_label": "知识库", "source_id": str(c.get("id", "")), "source_kind": "home"})
    for ex in (ws.get("writing_excerpts") or []):
        if not isinstance(ex, dict):
            continue
        for b in (ex.get("blocks") or []):
            if not isinstance(b, dict):
                continue
            if b.get("type") == "knowledge_card":
                out.append({"card": b, "source_label": str(ex.get("title", "") or "写作文集"),
                           "source_id": str(ex.get("id", "")), "source_kind": "writing"})
            elif b.get("type") == "card_block":
                for c in (b.get("cards") or []):
                    if isinstance(c, dict) and c.get("type") in ("knowledge", "knowledge_card"):
                        out.append({"card": c, "source_label": str(ex.get("title", "") or "写作文集"),
                                   "source_id": str(ex.get("id", "")), "source_kind": "writing"})
    # 写作文集 collections 树（深度优先，主页之后、口语之前）
    out.extend(_collect_from_writing_collections(ws, "knowledge_card"))

    out.extend(_collect_from_speaking_collections(ws, "knowledge_card"))
    return out
