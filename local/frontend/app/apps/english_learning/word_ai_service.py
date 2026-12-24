# -*- coding: utf-8 -*-
"""
AI 填充 / AI 解析 服务。

- AI 解析：将单词/短语发送给固定场景 AI，返回讲解（释义、近义词区分、例句）
- AI 填充：AI 自动填写批注、变体词、近义词、易混淆词、精选例句
  （只允许增加，不允许删除已有内容；批注允许修改）
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

from app.apps.english_learning.config import get_llm_config, is_llm_ready
from app.apps.english_learning.model import get_starred_examples


def _make_client():
    """构建 LLM 客户端。"""
    cfg = get_llm_config()
    api_key = str(cfg.get("api_key", "") or "").strip()
    if not api_key:
        raise ValueError("LLM 未配置，请在设置中填写 API Key")
    from app.common.llm_client import LlmClient

    return LlmClient(
        api_key=api_key,
        base_url=str(cfg.get("base_url", "") or "").strip() or "https://api.openai.com/v1",
        model=str(cfg.get("model", "gpt-4o-mini") or "").strip(),
        temperature=float(cfg.get("temperature", 0.35) or 0.35),
    )


def _chat_text(prompt: str) -> str:
    """调用 LLM 返回纯文本。后端作业入口优先，连不上时直连模型。"""
    from app.common.agent.job_client import backend_unreachable, run_job_text

    messages = [{"role": "user", "content": prompt}]
    try:
        return run_job_text(messages, scene="英语单词", temperature=0.35)
    except RuntimeError as exc:
        if not backend_unreachable(exc):
            raise
    client = _make_client()
    resp = client.chat(messages=messages, tools=None)
    return (resp.choices[0].message.content or "").strip()


def _chat_json(prompt: str) -> Dict[str, Any]:
    """调用 LLM 并解析 JSON。"""
    text = _chat_text(prompt)
    # 去除 markdown 代码块
    if text.startswith("```"):
        lines = text.split("\n")
        if lines and lines[0].strip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        if start >= 0:
            depth = 0
            for i in range(start, len(text)):
                if text[i] == "{":
                    depth += 1
                elif text[i] == "}":
                    depth -= 1
                    if depth == 0:
                        return json.loads(text[start : i + 1])
        raise ValueError(f"无法解析 AI 响应: {text[:200]}")


# ---------------------------------------------------------------------------
# AI 解析（非编辑模式，紫色按钮）
# ---------------------------------------------------------------------------

def ai_grade_sentence(lemma: str, sentence: str) -> Dict[str, Any]:
    """AI 批改用户用目标词造的句子。

    返回 {"ok": bool, "data": {...}|None, "error": str}。
    data = {
      "correct": bool,
      "scores": {"vividness":int,"typicality":int,"complexity":int,"correctness":int,"scene_fit":int},
      "overall": int, "comment": str,
    }
    评分维度：生动性 / 典型性 / 复杂性 / 是否正确 / 是否符合场景要求。
    """
    if not is_llm_ready():
        return {"ok": False, "data": None, "error": "AI 未配置，请先在设置中填写 LLM API Key。"}
    sentence = (sentence or "").strip()
    if not sentence:
        return {"ok": False, "data": None, "error": "句子为空，无法批改。"}
    prompt = (
        f"你是英语写作批改老师。学生用单词「{lemma}」造了一个句子：\n"
        f"「{sentence}」\n\n"
        "请从以下维度打分（每维 0-100 的整数）：\n"
        "1. vividness（生动性）：用词与表达是否生动、有画面感\n"
        "2. typicality（典型性）：是否符合该词的常见、地道用法\n"
        "3. complexity（复杂性）：句式结构是否丰富、有层次\n"
        "4. correctness（是否正确）：语法、用词、搭配是否正确，目标词是否用对\n"
        "5. scene_fit（是否符合场景要求）：句子语境是否自然、贴合日常 / 考试场景\n"
        "并给出 overall（综合 0-100）与一段中文点评 comment。\n"
        "只输出 JSON：\n"
        "{\n"
        '  "correct": true,\n'
        '  "scores": {"vividness": 80, "typicality": 75, "complexity": 70, "correctness": 90, "scene_fit": 85},\n'
        '  "overall": 82,\n'
        '  "comment": "点评..."\n'
        "}"
    )
    try:
        data = _chat_json(prompt)
        sc = data.get("scores") or {}
        data["scores"] = {
            k: int(sc.get(k, 0))
            for k in ("vividness", "typicality", "complexity", "correctness", "scene_fit")
        }
        data["overall"] = int(data.get("overall", 0))
        data["correct"] = bool(data.get("correct", False))
        return {"ok": True, "data": data, "error": ""}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "data": None, "error": f"AI 批改失败：{e}"}


def ai_analyze_word(word: str, existing_notes: str = "") -> str:
    """
    AI 解析单词：讲解主要释义（柯林斯等英文解释）、近义词区分、例句。
    返回 Markdown 格式的解析文本。
    """
    if not is_llm_ready():
        return "AI 未配置，请先在设置中填写 LLM API Key。"

    notes_hint = f"\n用户已有批注：\n{existing_notes}" if existing_notes else ""
    prompt = (
        f"你是一位英语词典专家。请详细讲解英文单词「{word}」。\n"
        "要求：\n"
        "1. 主要释义：参考柯林斯等权威词典，给出英文的准确解释，并附中文翻译\n"
        "2. 近义词区分：列出常见近义词并说明区别\n"
        "3. 例句：分别给出口语场景和写作场景的例句（附中文翻译）\n"
        "4. 常见搭配和用法提示\n"
        f"{notes_hint}\n"
        "请用清晰的 Markdown 格式输出。"
    )
    try:
        return _chat_text(prompt)
    except Exception as e:
        return f"AI 解析失败：{e}"


def ai_analyze_phrase(phrase: str, dependency: str = "") -> str:
    """AI 解析短语。"""
    if not is_llm_ready():
        return "AI 未配置，请先在设置中填写 LLM API Key。"

    dep_hint = f"\n该短语依赖词：{dependency}" if dependency else ""
    prompt = (
        f"你是一位英语词典专家。请详细讲解英文短语「{phrase}」。\n"
        "要求：\n"
        "1. 短语含义（中英文解释）\n"
        "2. 用法场景（口语/写作）\n"
        "3. 例句（附中文翻译）\n"
        "4. 相关短语或变形\n"
        f"{dep_hint}\n"
        "请用清晰的 Markdown 格式输出。"
    )
    try:
        return _chat_text(prompt)
    except Exception as e:
        return f"AI 解析失败：{e}"


# ---------------------------------------------------------------------------
# AI 填充（编辑/非编辑模式均可用）
# ---------------------------------------------------------------------------

def ai_fill_word(
    word_data: Dict[str, Any],
    sentences_v2: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    AI 填充单词的批注、变体词、近义词/易混淆词、精选例句。

    规则：
    - 批注：AI 可以修改
    - 变体词/近义词/易混淆词/精选例句：AI 只能增加，不能删除

    Args:
        word_data: 当前单词数据（包含已有内容）

    Returns:
        {
            "notes": str (新批注),
            "variant_words": [{"word": "", "note": ""}],
            "synonym_refs": [{"term": "", "note": ""}],
            "confusing_refs": [{"term": "", "note": ""}],
            "starred_examples": [{"en": "", "zh": ""}],
        }
    """
    if not is_llm_ready():
        raise ValueError("AI 未配置，请先在设置中填写 LLM API Key。")

    word = str(word_data.get("lemma", "") or word_data.get("text", ""))
    existing_notes = str(word_data.get("notes", "") or "")
    existing_variants = word_data.get("variant_words") or []
    existing_syns = word_data.get("synonym_refs") or []
    existing_confs = word_data.get("confusing_refs") or []
    if sentences_v2 is not None:
        existing_starred = get_starred_examples(word_data, sentences_v2)
    else:
        existing_starred = word_data.get("starred_examples") or []

    # 构建已有内容描述
    existing_info = f"单词：{word}\n"
    if existing_notes:
        existing_info += f"已有批注：{existing_notes}\n"
    if existing_variants:
        existing_info += f"已有变体词：{json.dumps(existing_variants, ensure_ascii=False)}\n"
    if existing_syns:
        terms = [str(s.get("term", "")) for s in existing_syns if isinstance(s, dict)]
        existing_info += f"已有近义词：{', '.join(terms)}\n"
    if existing_confs:
        terms = [str(s.get("term", "")) for s in existing_confs if isinstance(s, dict)]
        existing_info += f"已有易混淆词：{', '.join(terms)}\n"
    if existing_starred:
        existing_info += f"已有精选例句数：{len(existing_starred)}\n"

    prompt = (
        f"你是英语学习助手。请为单词「{word}」填充学习资料。\n"
        f"{existing_info}\n"
        "要求：\n"
        "1. 批注（notes）：可以修改和补充已有批注，加入用法说明、记忆技巧等\n"
        "2. 变体词（variant_words）：只能增加新词，不能删除已有的。如过去式、过去分词、现在分词、第三人称单数、复数等\n"
        "3. 近义词（synonym_refs）：只能增加新词，不能删除已有的\n"
        "4. 易混淆词（confusing_refs）：只能增加新词，不能删除已有的\n"
        "5. 精选例句（starred_examples）：只能增加新例句，不能删除已有的\n\n"
        "只输出 JSON：\n"
        "{\n"
        '  "notes": "批注文本",\n'
        '  "variant_words": [{"word": "词形", "note": "说明"}],\n'
        '  "synonym_refs": [{"term": "近义词", "note": "区别说明"}],\n'
        '  "confusing_refs": [{"term": "易混淆词", "note": "区别说明"}],\n'
        '  "starred_examples": [{"en": "英文例句", "zh": "中文翻译"}]\n'
        "}"
    )

    result = _chat_json(prompt)

    # 合并：AI 只能增加，不能删除
    merged: Dict[str, Any] = {}

    # 批注：AI 可以修改
    merged["notes"] = str(result.get("notes", "") or existing_notes)

    # 变体词：合并（不删除已有）
    existing_var_keys = {
        str(v.get("word", "")).lower()
        for v in existing_variants
        if isinstance(v, dict)
    }
    merged_variants = list(existing_variants)
    for v in result.get("variant_words") or []:
        if isinstance(v, dict):
            w = str(v.get("word", "")).strip()
            if w and w.lower() not in existing_var_keys:
                merged_variants.append({"word": w, "note": str(v.get("note", "") or "")})
    merged["variant_words"] = merged_variants

    # 近义词：合并
    existing_syn_keys = {
        str(s.get("term", "")).lower()
        for s in existing_syns
        if isinstance(s, dict)
    }
    merged_syns = list(existing_syns)
    for s in result.get("synonym_refs") or []:
        if isinstance(s, dict):
            t = str(s.get("term", "")).strip()
            if t and t.lower() not in existing_syn_keys:
                merged_syns.append({"word_id": "", "term": t, "note": str(s.get("note", "") or "")})
    merged["synonym_refs"] = merged_syns

    # 易混淆词：合并
    existing_conf_keys = {
        str(s.get("term", "")).lower()
        for s in existing_confs
        if isinstance(s, dict)
    }
    merged_confs = list(existing_confs)
    for s in result.get("confusing_refs") or []:
        if isinstance(s, dict):
            t = str(s.get("term", "")).strip()
            if t and t.lower() not in existing_conf_keys:
                merged_confs.append({"word_id": "", "term": t, "note": str(s.get("note", "") or "")})
    merged["confusing_refs"] = merged_confs

    # 精选例句：合并
    existing_ex_keys = {
        str(e.get("en", "")).strip().lower()
        for e in existing_starred
        if isinstance(e, dict)
    }
    new_starred: List[Dict[str, Any]] = []
    for e in result.get("starred_examples") or []:
        if isinstance(e, dict):
            en = str(e.get("en", "")).strip()
            if en and en.lower() not in existing_ex_keys:
                new_starred.append({
                    "en": en,
                    "zh": str(e.get("zh", "") or ""),
                })
    merged["starred_examples"] = new_starred

    return merged


# ---------------------------------------------------------------------------
# 阅读测试题生成 / 批改（普通 / 速读 / 测试 三模式中的「测试模式」）
# ---------------------------------------------------------------------------

def ai_generate_reading_questions(text: str, num: int = 8) -> List[Dict[str, Any]]:
    """调用 LLM 生成阅读理解测试题。

    text: 文章原文；num: 题目数量（按文章长度 5-15）。
    返回题目列表，每题为 {"q": 题干, "ref": 参考答案要点, "type": 类型}。
    """
    if not is_llm_ready():
        return _local_cloze_questions(text, num)
    clean = " ".join((text or "").split())[:6000]
    prompt = (
        "你是雅思阅读老师。请基于下面这篇文章出 "
        f"{num} 道阅读理解测试题，考察主旨、细节与推断。\n"
        "要求：1. 题目覆盖不同段落，避免重复。2. 每题给参考答案要点 ref。\n"
        "3. type 取值：main(主旨)/detail(细节)/infer(推断)。\n\n"
        "文章：\n" + clean + "\n\n只输出 JSON 数组：\n"
        '[{"q":"...","ref":"...","type":"detail"}]'
    )
    try:
        data = _chat_json(prompt)
        if isinstance(data, list):
            out = []
            for it in data[:num]:
                if isinstance(it, dict) and str(it.get("q", "")).strip():
                    out.append({
                        "q": str(it.get("q", "")).strip(),
                        "ref": str(it.get("ref", "") or "").strip(),
                        "type": str(it.get("type", "detail") or "detail"),
                    })
            if out:
                return out
    except Exception:
        pass
    return _local_cloze_questions(text, num)


def ai_grade_reading_answer(question: str, reference: str, user_answer: str) -> Dict[str, Any]:
    """对一道主观阅读题做批改，返回 {"score":0-100, "comment":str}。"""
    ua = (user_answer or "").strip()
    if not ua:
        return {"score": 0, "comment": "未作答"}
    if not is_llm_ready():
        return _local_grade(reference, ua)
    prompt = (
        "你是英语阅读批改老师。请根据参考答案，对学生的回答打分（0-100 整数）并给出简短中文点评。\n"
        f"题目：{question}\n参考答案要点：{reference}\n学生回答：{ua}\n"
        "只输出 JSON：{\"score\": 85, \"comment\": \"点评...\"}"
    )
    try:
        d = _chat_json(prompt)
        return {"score": int(d.get("score", 0)), "comment": str(d.get("comment", ""))}
    except Exception:
        return _local_grade(reference, ua)


def _local_cloze_questions(text: str, num: int) -> List[Dict[str, Any]]:
    """离线兜底：抽取若干句子，遮盖一个实词做填空。"""
    sents = re.split(r"(?<=[.!?])\s+", (text or "").strip())
    sents = [s for s in sents if len(s.split()) >= 6][: max(num, 4)]
    out = []
    for s in sents:
        words = s.split()
        cands = [i for i, w in enumerate(words) if len(re.sub(r"[^A-Za-z]", "", w)) >= 4]
        if not cands:
            continue
        i = cands[len(cands) // 2]
        key = re.sub(r"[^A-Za-z']", "", words[i])
        words[i] = "_____"
        out.append({"q": "填空：" + " ".join(words), "ref": key, "type": "cloze"})
        if len(out) >= num:
            break
    return out


def _local_grade(reference: str, user_answer: str) -> Dict[str, Any]:
    """极简本地评分：参考要点关键词命中率。"""
    ref_words = {w.lower() for w in re.findall(r"[A-Za-z]{3,}", reference or "")}
    ua_words = {w.lower() for w in re.findall(r"[A-Za-z]{3,}", user_answer or "")}
    if not ref_words:
        return {"score": 60, "comment": "（离线评分）已作答。"}
    hit = len(ref_words & ua_words) / len(ref_words)
    score = int(min(100, 40 + hit * 60))
    return {"score": score, "comment": f"（离线评分）命中参考要点约 {int(hit * 100)}%。"}


def suggest_link_draft(question: str, summary: str, members: List[Dict[str, Any]]) -> Dict[str, Any]:
    """问模型怎么区分这组词。只返回草稿，不写入联系组。"""
    asked = " ".join(str(question or "").split())
    rows = []
    for item in members or []:
        if not isinstance(item, dict):
            continue
        lemma = " ".join(str(item.get("lemma") or "").split())
        if not lemma:
            continue
        rows.append({"lemma": lemma, "note": " ".join(str(item.get("note") or "").split())})
    if not asked and not rows:
        raise ValueError("先写一个单词，或写一句想补充的区别")
    prompt = (
        "你在帮用户编辑一个还没保存的英语单词联系组。\n"
        "用户想知道这些词的区别，也可能还有一时想不起来的近义词。\n"
        "只补充单个英语单词，不要短语，不要句子。\n"
        "每个词给一句中文区别。整组给一句中文综述。\n"
        "用户已经写过的说明保持原意，只补空着的说明，并可以追加新单词。\n"
        f"用户的问题：{asked or '请区分这些词，并补上常见近义词'}\n"
        f"已有综述：{' '.join(str(summary or '').split()) or '（空）'}\n"
        f"已有词条：{json.dumps(rows, ensure_ascii=False)}\n"
        "只输出 JSON："
        '{"summary":"整组一句","members":[{"lemma":"constitute","note":"一句区别"}]}'
    )
    data = _chat_json(prompt)
    found = data.get("members") if isinstance(data, dict) else None
    return {
        "summary": " ".join(str((data or {}).get("summary") or "").split()),
        "members": found if isinstance(found, list) else [],
    }


def merge_link_draft(
    summary: str,
    members: List[Dict[str, Any]],
    suggestion: Dict[str, Any],
) -> Dict[str, Any]:
    """把模型草稿合并进当前表单。已写的说明和综述留下，短语不收。"""
    from app.apps.english_learning.unified_lookup import QueryKind, classify_query
    from app.apps.english_learning.word_links import lemma_key

    current: List[Dict[str, str]] = []
    index: Dict[str, Dict[str, str]] = {}
    for item in members or []:
        if not isinstance(item, dict):
            continue
        lemma = " ".join(str(item.get("lemma") or "").split())
        note = " ".join(str(item.get("note") or "").split())
        if not lemma:
            continue
        row = {"lemma": lemma, "note": note}
        current.append(row)
        key = lemma_key(lemma)
        if key and key not in index:
            index[key] = row

    for item in (suggestion or {}).get("members") or []:
        if not isinstance(item, dict):
            continue
        lemma = " ".join(str(item.get("lemma") or "").split())
        note = " ".join(str(item.get("note") or "").split())[:120]
        if not lemma or classify_query(lemma) != QueryKind.WORD:
            continue
        if not re.fullmatch(r"[A-Za-z][A-Za-z'-]*", lemma):
            continue
        key = lemma_key(lemma)
        existing = index.get(key)
        if existing is None:
            row = {"lemma": lemma, "note": note}
            current.append(row)
            index[key] = row
        elif not existing["note"] and note:
            existing["note"] = note

    written = " ".join(str(summary or "").split())
    suggested = " ".join(str((suggestion or {}).get("summary") or "").split())[:80]
    return {"summary": written or suggested, "members": current}


def ai_fill_phrase(
    phrase_data: Dict[str, Any],
    sentences_v2: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """AI 填充短语（同单词逻辑，但短语没有变体词）。"""
    if not is_llm_ready():
        raise ValueError("AI 未配置，请先在设置中填写 LLM API Key。")

    phrase = str(phrase_data.get("text", "") or phrase_data.get("lemma", ""))
    existing_notes = str(phrase_data.get("notes", "") or "")
    existing_syns = phrase_data.get("synonym_refs") or []
    existing_confs = phrase_data.get("confusing_refs") or []
    if sentences_v2 is not None:
        existing_starred = get_starred_examples(phrase_data, sentences_v2)
    else:
        existing_starred = phrase_data.get("starred_examples") or []

    existing_info = f"短语：{phrase}\n"
    dep = str(phrase_data.get("dependency", "") or "")
    if dep:
        existing_info += f"依赖词：{dep}\n"
    if existing_notes:
        existing_info += f"已有批注：{existing_notes}\n"

    prompt = (
        f"你是英语学习助手。请为短语「{phrase}」填充学习资料。\n"
        f"{existing_info}\n"
        "要求：\n"
        "1. 批注（notes）：可以修改和补充\n"
        "2. 近义词（synonym_refs）：只能增加\n"
        "3. 易混淆词（confusing_refs）：只能增加\n"
        "4. 精选例句（starred_examples）：只能增加\n\n"
        "只输出 JSON：\n"
        "{\n"
        '  "notes": "批注文本",\n'
        '  "synonym_refs": [{"term": "近义词", "note": "区别"}],\n'
        '  "confusing_refs": [{"term": "易混淆词", "note": "区别"}],\n'
        '  "starred_examples": [{"en": "英文例句", "zh": "中文翻译"}]\n'
        "}"
    )

    result = _chat_json(prompt)

    merged: Dict[str, Any] = {}
    merged["notes"] = str(result.get("notes", "") or existing_notes)

    # 近义词合并
    existing_syn_keys = {
        str(s.get("term", "")).lower() for s in existing_syns if isinstance(s, dict)
    }
    merged_syns = list(existing_syns)
    for s in result.get("synonym_refs") or []:
        if isinstance(s, dict):
            t = str(s.get("term", "")).strip()
            if t and t.lower() not in existing_syn_keys:
                merged_syns.append({"word_id": "", "term": t, "note": str(s.get("note", "") or "")})
    merged["synonym_refs"] = merged_syns

    # 易混淆词合并
    existing_conf_keys = {
        str(s.get("term", "")).lower() for s in existing_confs if isinstance(s, dict)
    }
    merged_confs = list(existing_confs)
    for s in result.get("confusing_refs") or []:
        if isinstance(s, dict):
            t = str(s.get("term", "")).strip()
            if t and t.lower() not in existing_conf_keys:
                merged_confs.append({"word_id": "", "term": t, "note": str(s.get("note", "") or "")})
    merged["confusing_refs"] = merged_confs

    # 精选例句合并
    existing_ex_keys = {
        str(e.get("en", "")).strip().lower() for e in existing_starred if isinstance(e, dict)
    }
    new_starred: List[Dict[str, Any]] = []
    for e in result.get("starred_examples") or []:
        if isinstance(e, dict):
            en = str(e.get("en", "")).strip()
            if en and en.lower() not in existing_ex_keys:
                new_starred.append({
                    "en": en,
                    "zh": str(e.get("zh", "") or ""),
                })
    merged["starred_examples"] = new_starred

    return merged
