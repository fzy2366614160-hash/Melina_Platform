"""AI 解析扩展模块。

在现有 vocab_llm.py（词条生成）基础上新增：
1. explain_meaning(word, sentence) —— 在具体语境中解释单词含义（释义解析）
2. search_usage_cases(word, context) —— 搜索该词在不同语境的用法案例
3. analyze_writing_usage(word) —— 分析单词在写作/口语中的典型用法
4. ocr_translate(image_base64) —— 截图 OCR + 翻译（多模态）
5. evaluate_speaking(audio_text, topic) —— 口语评分（可选 STT）
6. evaluate_writing(essay, topic) —— 写作评分
"""

from __future__ import annotations

import base64
import json
from datetime import datetime
from typing import Any, Dict, List, Optional

from app.apps.english_learning.config import (
    get_llm_config,
    get_multimodal_config,
    get_stt_config,
    is_llm_ready,
    is_multimodal_ready,
)


def _make_llm_client(config: Optional[Dict[str, Any]] = None):
    """构建 LLM 客户端。未配置则抛出带提示的异常。"""
    cfg = config or get_llm_config()
    api_key = str(cfg.get("api_key", "") or "").strip()
    if not api_key:
        raise ValueError(
            "LLM 未配置。请在 local/frontend/app/apps/english_learning/config.py "
            "或 data/english_learning/config.json 中填写 llm.api_key 和 llm.model。"
        )
    from app.common.llm_client import LlmClient

    return LlmClient(
        api_key=api_key,
        base_url=str(cfg.get("base_url", "") or "").strip() or "https://api.openai.com/v1",
        model=str(cfg.get("model", "gpt-4o-mini") or "").strip(),
        temperature=float(cfg.get("temperature", 0.35) or 0.35),
    )


def _relax_json_text(text: str) -> str:
    """把字符串值里的裸换行、回车、制表符转成 JSON 转义，避免解析中断。"""
    out: List[str] = []
    in_string = False
    escaped = False
    for ch in text:
        if in_string:
            if escaped:
                out.append(ch)
                escaped = False
                continue
            if ch == "\\":
                out.append(ch)
                escaped = True
                continue
            if ch == '"':
                in_string = False
                out.append(ch)
                continue
            if ch == "\n":
                out.append("\\n")
                continue
            if ch == "\r":
                out.append("\\r")
                continue
            if ch == "\t":
                out.append("\\t")
                continue
            if ord(ch) < 32:
                out.append("\\u%04x" % ord(ch))
                continue
            out.append(ch)
            continue
        if ch == '"':
            in_string = True
        out.append(ch)
    return "".join(out)


def _loads_model_json(content: str) -> Dict[str, Any]:
    """解析模型输出的 JSON。允许字符串里夹着未转义的换行。"""
    text = (content or "").strip()
    if text.startswith("```"):
        lines = text.split("\n")
        if lines and lines[0].strip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    candidates = [text]
    start = text.find("{")
    if start >= 0:
        depth = 0
        for i in range(start, len(text)):
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
                if depth == 0:
                    candidates.append(text[start : i + 1])
                    break
    last_error = ""
    for blob in candidates:
        for attempt in (blob, _relax_json_text(blob)):
            try:
                data = json.loads(attempt)
            except json.JSONDecodeError as exc:
                last_error = str(exc)
                continue
            if isinstance(data, dict):
                return data
    raise ValueError(f"无法解析 LLM 响应为 JSON: {last_error or text[:200]}")


def _remember_fallback_usage(resp: Any, scene: str, model: str) -> None:
    """后端作业没连上时，直连调用也要记进同一份用量日志。"""
    try:
        from app.common.project_paths import repo_root
        from app.common.storage import JsonStorage
        from app.common.token_counter import normalize_usage

        JsonStorage(repo_root()).append_log(
            {
                "event": "llm_usage",
                "scene": str(scene or "英语学习")[:80],
                "model": model,
                "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "usage": normalize_usage(getattr(resp, "usage", None)),
            }
        )
    except Exception:
        return


def _complete_messages(
    messages: List[Dict[str, str]],
    config: Optional[Dict[str, Any]] = None,
    scene: str = "英语学习",
    role_id: str = "",
    word_links: bool = False,
) -> str:
    """优先走统一作业入口。后端没启动时仍用模型登记里的密钥直连。"""
    from app.common.agent.job_client import backend_unreachable, run_job_text

    try:
        return run_job_text(
            messages, scene=scene, role_id=role_id, temperature=0.35, word_links=word_links,
        )
    except RuntimeError as exc:
        if not backend_unreachable(exc):
            raise
    if word_links:
        return _complete_with_local_word_links(messages, config, scene)
    client = _make_llm_client(config)
    resp = client.chat(messages=messages, tools=None)
    _remember_fallback_usage(resp, scene, str(getattr(client, "model", "") or ""))
    return (resp.choices[0].message.content or "").strip()


def _complete_with_local_word_links(
    messages: List[Dict[str, str]],
    config: Optional[Dict[str, Any]],
    scene: str,
) -> str:
    """后端没开时，写作助手仍能把词收进当前这份英语数据。"""
    import json

    from app.apps.english_learning.word_link_sync import apply_live
    from app.common.shared_modules import load as load_shared

    client = _make_llm_client(config)
    tools = list(load_shared("word_links").TOOL_DEFINITIONS)
    working: List[Dict[str, Any]] = [
        {
            "role": "system",
            "content": (
                "用户在比较几个词、问区别或问同义词时，先 english_word_groups_list，"
                "再 english_word_groups_add。已有组只补缺少的词。批改、润色、续写不要建组。"
            ),
        }
    ]
    working.extend(dict(item) for item in messages)
    for _ in range(4):
        resp = client.chat(messages=working, tools=tools)
        _remember_fallback_usage(resp, scene, str(getattr(client, "model", "") or ""))
        message = resp.choices[0].message
        calls = getattr(message, "tool_calls", None) or []
        if not calls:
            return str(message.content or "").strip()
        working.append(
            {
                "role": "assistant",
                "content": message.content or "",
                "tool_calls": [
                    {
                        "id": str(getattr(call, "id", "") or ""),
                        "type": "function",
                        "function": {
                            "name": str(getattr(getattr(call, "function", None), "name", "") or ""),
                            "arguments": str(getattr(getattr(call, "function", None), "arguments", "") or "{}"),
                        },
                    }
                    for call in calls
                ],
            }
        )
        for call in calls:
            fn = getattr(call, "function", None)
            name = str(getattr(fn, "name", "") or "")
            try:
                args = json.loads(str(getattr(fn, "arguments", "") or "{}"))
            except Exception:
                args = {}
            working.append(
                {
                    "role": "tool",
                    "tool_call_id": str(getattr(call, "id", "") or ""),
                    "name": name,
                    "content": apply_live(name, args if isinstance(args, dict) else {}),
                }
            )
    resp = client.chat(messages=working, tools=None)
    _remember_fallback_usage(resp, scene, str(getattr(client, "model", "") or ""))
    return str(resp.choices[0].message.content or "").strip()


def _chat_json(messages: List[Dict[str, str]], config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """调用 LLM 并解析 JSON 响应。"""
    return _loads_model_json(_complete_messages(messages, config))


# ---------------------------------------------------------------------------
# 1. 释义解析
# ---------------------------------------------------------------------------

def explain_meaning(word: str, sentence: str) -> Dict[str, Any]:
    """在具体语境中解释单词含义。

    Returns:
        {
            "word": "...",
            "context_meaning": "在此句中的具体含义",
            "context_meaning_en": "English explanation in context",
            "pos_in_context": "词性",
            "translation": "整句翻译",
            "note": "用法说明"
        }
    """
    prompt = (
        "你是英语词典助手。给定一个英文单词和包含该词的句子，请分析该词在此语境中的具体含义。\n"
        "只输出 JSON，格式如下：\n"
        "{\n"
        '  "word": "原词",\n'
        '  "context_meaning": "在此句中的具体含义（中文）",\n'
        '  "context_meaning_en": "English meaning in this context",\n'
        '  "pos_in_context": "词性",\n'
        '  "translation": "整句中文翻译",\n'
        '  "note": "用法说明（可选）"\n'
        "}\n"
        f"单词: {word}\n"
        f"句子: {sentence}"
    )
    return _chat_json([{"role": "user", "content": prompt}])


# ---------------------------------------------------------------------------
# 2. 用法案例搜索
# ---------------------------------------------------------------------------

def search_usage_cases(word: str, context: str = "", count: int = 5) -> Dict[str, Any]:
    """搜索该词在不同语境的用法案例。

    Returns:
        {
            "word": "...",
            "common_patterns": ["常用搭配1", "常用搭配2"],
            "usage_cases": [
                {
                    "context": "场景描述",
                    "example_en": "英文例句",
                    "example_zh": "中文翻译",
                    "usage_note": "用法说明"
                }
            ],
            "collocations": ["常见搭配1", "常见搭配2"]
        }
    """
    context_hint = f"\n用户关注语境: {context}" if context else ""
    prompt = (
        "你是英语用法专家。给定一个英文单词，生成它在不同语境下的用法案例。\n"
        f"请生成 {count} 个不同场景的用法案例。\n"
        "只输出 JSON：\n"
        "{\n"
        '  "word": "原词",\n'
        '  "common_patterns": ["常用搭配1", "常用搭配2", "常用搭配3"],\n'
        '  "usage_cases": [\n'
        '    {"context": "场景", "example_en": "英文例句", "example_zh": "中文", "usage_note": "说明"}\n'
        "  ],\n"
        '  "collocations": ["常见搭配列表"]\n'
        "}\n"
        f"单词: {word}{context_hint}"
    )
    return _chat_json([{"role": "user", "content": prompt}])


# ---------------------------------------------------------------------------
# 3. 写作/口语用法分析
# ---------------------------------------------------------------------------

def analyze_writing_usage(word: str) -> Dict[str, Any]:
    """分析单词在写作/口语中的典型用法。"""
    prompt = (
        f"分析英文单词「{word}」在学术写作和日常口语中的典型用法。\n"
        "只输出 JSON：\n"
        "{\n"
        '  "word": "原词",\n'
        '  "formal_writing": {"examples": ["书面用法例句"], "tips": "书面用法建议"},\n'
        '  "spoken": {"examples": ["口语用法例句"], "tips": "口语用法建议"},\n'
        '  "register": "语域说明",\n'
        '  "common_mistakes": ["常见错误1", "常见错误2"]\n'
        "}"
    )
    return _chat_json([{"role": "user", "content": prompt}])


# ---------------------------------------------------------------------------
# 4. 截图 OCR + 翻译（多模态）
# ---------------------------------------------------------------------------

def ocr_translate(image_base64: str, target_lang: str = "zh") -> Dict[str, Any]:
    """截图 OCR + 翻译（多模态大模型）。

    需配置 multimodal 模型（如 gpt-4o / qwen-vl-max）。
    未配置时抛出带提示的异常。

    Returns:
        {
            "recognized_text": "识别出的英文文本",
            "translated_text": "翻译结果",
            "detected_words": ["可加入词库的单词列表"]
        }
    """
    if not is_multimodal_ready():
        raise ValueError(
            "多模态模型未配置。请在 config.json 中填写 multimodal.model "
            "（如 gpt-4o 或 qwen-vl-max）。"
        )

    cfg = get_multimodal_config()
    from app.common.llm_client import LlmClient

    client = LlmClient(
        api_key=str(cfg.get("api_key", "")).strip(),
        base_url=str(cfg.get("base_url", "") or "").strip() or "https://api.openai.com/v1",
        model=str(cfg.get("model", "")).strip(),
        temperature=0.2,
    )

    prompt_text = (
        f"请识别图片中的英文文本并翻译为{('中文' if target_lang == 'zh' else target_lang)}。"
        "只输出 JSON：\n"
        "{\n"
        '  "recognized_text": "识别出的英文原文",\n'
        '  "translated_text": "翻译结果",\n'
        '  "detected_words": ["值得学习的生词"]\n'
        "}"
    )

    messages = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": prompt_text},
                {
                    "type": "image_url",
                    "image_url": {
                        "url": f"data:image/png;base64,{image_base64}",
                    },
                },
            ],
        }
    ]
    resp = client.chat(messages=messages, tools=None)
    content = (resp.choices[0].message.content or "").strip()
    if content.startswith("```"):
        lines = content.split("\n")
        if lines and lines[0].strip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        content = "\n".join(lines).strip()
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        return {
            "recognized_text": content,
            "translated_text": "",
            "detected_words": [],
        }


# ---------------------------------------------------------------------------
# 5. 口语评分（需 STT）
# ---------------------------------------------------------------------------

def evaluate_speaking(audio_text: str, topic: str) -> Dict[str, Any]:
    """口语评分（基于转写文本）。"""
    if not is_llm_ready():
        raise ValueError("LLM 未配置，无法评分口语。")
    prompt = (
        f"口语题目: {topic}\n"
        f"用户回答（转写文本）: {audio_text}\n\n"
        "请从流利度、词汇、语法、内容四个维度评分（0-10），并给出改进建议。\n"
        "只输出 JSON：\n"
        "{\n"
        '  "scores": {"fluency": 0, "vocabulary": 0, "grammar": 0, "content": 0},\n'
        '  "overall": 0,\n'
        '  "feedback": "总体评价",\n'
        '  "suggestions": ["改进建议1", "改进建议2"]\n'
        "}"
    )
    return _chat_json([{"role": "user", "content": prompt}])


def safe_evaluate_speaking(audio_text: str, topic: str) -> Dict[str, Any]:
    try:
        return evaluate_speaking(audio_text, topic)
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}


def format_speaking_grade_plain(res: Dict[str, Any]) -> str:
    if not isinstance(res, dict):
        return "评分失败：无效结果"
    if res.get("error"):
        return f"评分失败：{res['error']}"
    scores = res.get("scores") if isinstance(res.get("scores"), dict) else {}
    lines = [f"【综合 {res.get('overall', '')}/10】"]
    fb = str(res.get("feedback", "") or "").strip()
    if fb:
        lines.append(fb)
    if scores:
        parts = []
        for k, label in (
            ("fluency", "流利"),
            ("vocabulary", "词汇"),
            ("grammar", "语法"),
            ("content", "内容"),
        ):
            if k in scores:
                parts.append(f"{label} {scores[k]}")
        if parts:
            lines.append(" · ".join(parts))
    for s in (res.get("suggestions") or [])[:6]:
        if s:
            lines.append(f"• {s}")
    return "\n".join(lines)


def generate_blind_speaking_question(
    q_type: str,
    l1_title: str,
    l2_title: str,
    scene_hint: str = "",
) -> Dict[str, Any]:
    """盲题模考：依据场景与题型生成一道口语题。"""
    from app.apps.english_learning import model as elm

    if not is_llm_ready():
        raise ValueError("LLM 未配置，无法生成盲题。")
    q_type = q_type if q_type in elm.SPOKEN_QUESTION_TYPES else "basic"
    type_desc = elm.SPOKEN_QUESTION_TYPES[q_type]
    hint = (scene_hint or "").strip()[:500]
    prompt = (
        "You are an English speaking examiner (oral instructor).\n"
        f"Scene category (L1): {l1_title}\n"
        f"Sub-scene (L2): {l2_title}\n"
        f"Question type: {type_desc}\n"
        f"Additional context: {hint or '(none)'}\n\n"
        "Generate ONE exam question in English for the candidate.\n"
        "For dialogue type, include a short examiner opening line for role-play.\n"
        "Output JSON only:\n"
        "{\n"
        '  "question": "main question text in English",\n'
        '  "hints": ["optional brief hint in English"],\n'
        '  "follow_up": "optional examiner line for dialogue"\n'
        "}"
    )
    raw = _chat_json([{"role": "user", "content": prompt}])
    question = str(raw.get("question", "") or "").strip()
    if not question:
        raise ValueError("LLM 未返回有效题干")
    hints = raw.get("hints") if isinstance(raw.get("hints"), list) else []
    follow = str(raw.get("follow_up", "") or "").strip()
    return {
        "question": question,
        "hints": [str(h).strip() for h in hints if str(h).strip()],
        "follow_up": follow,
        "q_type": q_type,
        "scene_l1": l1_title,
        "scene_l2": l2_title,
    }


def safe_generate_blind_speaking_question(
    q_type: str,
    l1_title: str,
    l2_title: str,
    scene_hint: str = "",
) -> Dict[str, Any]:
    try:
        return generate_blind_speaking_question(q_type, l1_title, l2_title, scene_hint)
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}


# ---------------------------------------------------------------------------
# 6. 写作评分
# ---------------------------------------------------------------------------

def evaluate_writing(essay: str, topic: str) -> Dict[str, Any]:
    """写作评分。"""
    if not is_llm_ready():
        raise ValueError("LLM 未配置，无法评分写作。")
    prompt = (
        f"写作题目: {topic}\n"
        f"用户作文: {essay}\n\n"
        "请从词汇、语法、逻辑、内容四个维度评分（0-10），并给出改进建议。\n"
        "只输出 JSON：\n"
        "{\n"
        '  "scores": {"vocabulary": 0, "grammar": 0, "logic": 0, "content": 0},\n'
        '  "overall": 0,\n'
        '  "feedback": "总体评价",\n'
        '  "corrections": [{"original": "原句", "corrected": "修正句", "reason": "原因"}],\n'
        '  "suggestions": ["改进建议"]\n'
        "}"
    )
    return _chat_json([{"role": "user", "content": prompt}])


def safe_evaluate_writing(essay: str, topic: str) -> Dict[str, Any]:
    try:
        return evaluate_writing(essay, topic)
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}


def format_writing_grade_html(res: Dict[str, Any]) -> str:
    """练习面板用 HTML 评分摘要。"""
    if not isinstance(res, dict):
        return "<span style='color:#ef4444'>评分失败：无效结果</span>"
    if res.get("error"):
        return f"<span style='color:#ef4444'>评分失败：{res['error']}</span>"
    scores = res.get("scores") if isinstance(res.get("scores"), dict) else {}
    overall = res.get("overall", 0)
    feedback = str(res.get("feedback", "") or "")
    corrections = res.get("corrections") or []
    suggestions = res.get("suggestions") or []
    html = f"<h3>综合评分: {overall}/10</h3><table>"
    for k, v in scores.items():
        html += f"<tr><td style='color:#94a3b8'>{k}</td><td>: {v}/10</td></tr>"
    html += "</table>"
    if feedback:
        html += f"<p>{feedback}</p>"
    if corrections:
        html += "<p><b>修改建议:</b><ul>"
        for c in corrections:
            if isinstance(c, dict):
                html += (
                    f"<li>{c.get('original', '')} → "
                    f"<b>{c.get('corrected', '')}</b> ({c.get('reason', '')})</li>"
                )
        html += "</ul></p>"
    if suggestions:
        html += "<p><b>改进方向:</b><ul>"
        for s in suggestions:
            if s:
                html += f"<li>{s}</li>"
        html += "</ul></p>"
    return html


# ---------------------------------------------------------------------------
# 6.5 雅思写作 - 多轮对话 & 严格批改（文章卡片用）
# ---------------------------------------------------------------------------
def _chat_text(
    messages: List[Dict[str, str]],
    config: Optional[Dict[str, Any]] = None,
    scene: str = "英语学习",
) -> str:
    """纯文本多轮对话（不要求 JSON）。比较词、问区别、问同义词时可以写入联系组。"""
    return _complete_messages(messages, config, scene=scene, word_links=True)


def chat_essay(history: List[Dict[str, str]], topic: str, essay: str) -> str:
    """文章卡片的 AI 对话：上下文含作文题目与当前全文，给出写作建议等。"""
    if not is_llm_ready():
        raise ValueError("LLM 未配置，无法进行写作对话。")
    system = (
        "你是严格的英语写作导师。学生的作文是英文。"
        "凡是改写、优化句、优化段、替换词，必须用英文，禁止把作文翻译成中文。"
        "可以在英文稿后面用简短中文说明原因，中文不能代替英文正文。"
        "只围绕题目和当前全文给具体建议（结构、论证、用词、语法）。"
        "不要另写一篇新文章，除非用户明确要求重写。"
    )
    ctx = (
        f"[作文题目]\n{topic}\n\n[当前全文]\n{essay}\n"
    )
    messages: List[Dict[str, str]] = [{"role": "system", "content": system}]
    # 把题目与全文作为首条 user 上下文注入
    messages.append({"role": "user", "content": ctx})
    for m in history:
        role = m.get("role")
        content = m.get("content", "")
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content})
    return _chat_text(messages)


_USAGE_GUIDE = (
    "如果用户是在问某个意思怎么说、某个词怎么用、有哪些说法：\n"
    "只列 4 到 6 个英文说法。每个说法单独一行，后面用破折号加上不超过 12 个字的使用场合。\n"
    "不要补全他正在写的句子，不要续写段落，不要写「总结」，不要把说法嵌进作文。\n"
    "不要只给一句译文，也不要写例句段落。\n"
)


def classify_writing_ask(text: str) -> str:
    """只有明确在问某个说法怎么讲，才走用法列表。其余都当写作问题回答。"""
    t = (text or "").strip()
    if any(key in t for key in (
        "知识卡", "单词卡", "短语卡", "句子卡",
        "整理一下", "整理到", "帮我整理", "记到卡", "记下来",
        "新建卡", "创建卡", "写入卡", "加到卡", "做成卡",
    )):
        return "file"
    if any(key in t for key in (
        "怎么说", "怎么表达", "怎么翻译", "英文怎么",
        "用什么词", "用哪个词", "哪个词", "什么区别", "有什么区别",
        "多种用法", "多个用法", "几种说法", "几种用法", "什么用法",
        "同义词", "地道说法",
    )):
        return "lookup"
    if any(key in t for key in ("下一句", "接着写", "往下写", "这一句怎么写")):
        return "next"
    return "write"


def _needs_essay(text: str) -> bool:
    return any(key in (text or "") for key in (
        "这段", "这一段", "本段", "全文", "整篇", "我写的", "这句",
        "润色", "优化", "改一下", "批改", "我的文章",
    ))


def chat_lookup(question: str) -> Dict[str, Any]:
    """只回答一个说法问题。不读文章，不补句子。"""
    if not is_llm_ready():
        raise ValueError("LLM 未配置，无法进行写作对话。")
    system = (
        "用户在问一个中文意思有哪些英文说法，或一个词有哪些用法。\n"
        "只列说法。不要续写文章，不要补全句子，不要总结他的段落，不要写引言。\n"
        + _USAGE_GUIDE
    )
    answer = _chat_text(
        [
            {"role": "system", "content": system},
            {"role": "user", "content": question},
        ],
        scene="英语写作",
    )
    return {"answer": answer or "（没有回答）", "actions": []}

_OPTIMIZE_GUIDE = (
    "如果用户是在要求优化、修改、润色某一段或全文，必须按下面五节依次写完。"
    "不能只交一段修改后的文章：\n"
    "【语法】先评价用户原文的语法。指出有问题的原句，说明错在哪里。\n"
    "【顺稿】在当前段落的观点、例子和顺序上优化，给出完整英文段落。不要换成另一套论点。\n"
    "【思路】评价这段的思路和逻辑缺陷，写明应该怎么调整。\n"
    "【另写】再写一段不沿用户原来想法的英文段落，并说明这段在论证什么。\n"
    "【用词】对照用户原文，指出偏低级或带着中文思维的词。每个词单独成条，"
    "给出至少三个英文优化方案，并各用很短的中文说明差别。"
    "例如 highly → significantly（程度更明确）；considerably（幅度大）；markedly（变化明显）。\n"
)


def chat_essay_turn(
    topic: str,
    essay: str,
    question: str,
    cards_brief: str,
    previous: str = "",
) -> Dict[str, Any]:
    """回答写作问题。用法题才列说法；开头、立场、追问都直接回答。"""
    if not is_llm_ready():
        raise ValueError("LLM 未配置，无法进行写作对话。")
    del cards_brief
    if classify_writing_ask(question) == "lookup":
        return chat_lookup(question)
    revising = any(key in (question or "") for key in ("润色", "优化", "改一下", "批改"))
    system = (
        "你是雅思写作教练。直接回答用户这一句问的事，用中文讲清楚，再给英文。\n"
        "问开头、第一句、第一段：第一句只改写题目，不要表态，不要写原因。"
        "不要建议 Firstly、To begin with、Initially、In the first place、At the outset。\n"
        "问立场：只用一句话亮明观点，不要展开正文。\n"
        "用户在反驳你、追问「为什么」：先回答他的问题，不要改去列词，不要把中文问题翻译成英文说法。\n"
        "没让你续写，就不要补下一段。没让你润色，就不要写五节优化。\n"
        "不要写入卡片。不要输出 JSON。\n"
        + (_OPTIMIZE_GUIDE if revising else "")
    )
    parts = [f"题目：{topic}"]
    if previous.strip():
        parts.append("上一轮对话：\n" + previous.strip())
    if _needs_essay(question):
        parts.append(f"文章卡正文：\n{essay or '（还没有正文）'}")
    parts.append(f"用户这轮的问题：\n{question}")
    user = "\n\n".join(parts)
    answer = _chat_text([
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ])
    return {"answer": answer or "（没有回答）", "actions": []}


def _sentence_job(para_no: int, sent_no: int, started: bool) -> str:
    """按段、句告诉模型这一句只许做哪一步。"""
    if para_no <= 1 and sent_no <= 1:
        job = "引言第 1 句：用一句话改写题目，不要表态，不要写原因。"
    elif para_no <= 1 and sent_no == 2:
        job = "引言第 2 句：只用一句话亮明立场。不要写原因、例子、影响，不要进入正文。"
    elif para_no <= 1:
        job = "还在引言：用一句话收束或预告正文结构。不要展开论证。"
    elif sent_no <= 1:
        job = "新一段的第 1 句：只写主题句，点明本段要论证的一个点。不要把例子写进这一句。"
    else:
        job = "承接上一句，只推进本段这一个点。不要跳到下一段，不要另起一套论点。"
    if started:
        job += "这一句已经有开头，三种写法都接着已有的词写完，不要另起一句。"
    return job


def coach_writing(kind: str, topic: str, essay: str, snap: Dict[str, Any]) -> str:
    """按光标位置给下一句写法，或只评当前这一段。不抄写已经写好的段落。"""
    if not is_llm_ready():
        raise ValueError("LLM 未配置，无法协助写作。")
    snap = snap or {}
    para_no = int(snap.get("para_no") or 1)
    sent_no = int(snap.get("sent_no") or 1)
    started = bool(snap.get("started"))
    if kind == "para":
        task = (
            "只评价光标所在的这一段，最多四句。点到具体的句子。"
            "不要重写整篇文章，不要先写一段开场白。"
        )
    else:
        task = (
            "不要开场白，不要写「当前句子已经结束了」「接下来可以」"
            "「可以从以下几个方面」「进一步解释」「积极影响」「负面影响」。\n"
            "先用不超过 12 个字点明这一句该干什么，然后只给三句英文，"
            "每句单独成行，句前写 1. 2. 3.。不要解释，不要小标题，不要在一句下面再挂一段。\n"
            + _sentence_job(para_no, sent_no, started)
        )
    system = "你是雅思写作教练。英文句子保持英文。直接写，不要输出 JSON。\n" + task
    paragraph = str(snap.get("paragraph") or "").strip()
    user = (
        f"题目：{topic}\n\n"
        f"位置：第 {para_no} 段，第 {sent_no} 句。"
        f"{'这一句已经开头。' if started else '这一句还没开始。'}\n\n"
        f"当前段落：\n{paragraph or essay or '（还没有正文）'}\n\n"
        f"这一句已经写下的部分：{snap.get('sentence_before') or '（还没有）'}\n"
        f"这一句光标后面的部分：{snap.get('sentence_after') or '（没有）'}"
    )
    return _chat_text(
        [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        scene="英语写作",
    ) or "（没有回答）"


def file_knowledge_card(
    topic: str, question: str, answer: str, cards_brief: str,
) -> Dict[str, Any]:
    """把这一轮里的用法优化整理成知识卡上的多条。不收录整段修改稿。"""
    if not is_llm_ready():
        raise ValueError("LLM 未配置，无法整理知识卡。")
    system = (
        "你只做一件事：把材料整理成知识卡上的多条。不要续写文章，不要写下一句。\n"
        "不要创建单词卡或短语卡，不要把完整段落写进 answer。\n"
        "用户点了名的词，每个词单独一条。没点名时，从材料里抽可以复习的说法，最多 6 条。\n"
        "question 用中文写成可复习的问法，例如：写作里 highly 可以换成哪些更准确的说法。\n"
        "answer 只列英文说法，每个说法后面加很短的中文差别。不要粘贴整段讲解。\n"
        "这几条放在同一张知识卡上。主题接近就填已有知识卡的 card_id；"
        "没有合适的就共用一个短 title，不要用「未命名」。"
        "只输出 JSON，不要其它文字：\n"
        '{"items":[{"card_id":"","title":"","question":"","answer":""}]}'
    )
    user = (
        f"题目：{topic}\n\n"
        f"已有卡片：\n{cards_brief or '（还没有知识卡）'}\n\n"
        f"用户问题：\n{question}\n\n"
        f"这一轮的回答：\n{answer}"
    )
    data = _chat_json([
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ])
    return {"items": _knowledge_items(data)}


def _knowledge_items(data: Dict[str, Any]) -> List[Dict[str, str]]:
    raw = data.get("items") if isinstance(data.get("items"), list) else None
    if raw is None and (data.get("question") or data.get("answer")):
        raw = [data]
    items: List[Dict[str, str]] = []
    for item in raw or []:
        if not isinstance(item, dict):
            continue
        question = str(item.get("question") or "").strip()
        answer = str(item.get("answer") or "").strip()
        if not question and not answer:
            continue
        title = str(item.get("title") or "").strip()
        if title == "未命名":
            title = ""
        items.append({
            "card_id": str(item.get("card_id") or "").strip(),
            "title": title,
            "question": question,
            "answer": answer,
        })
    return items


def chat_essay_followup(
    topic: str,
    essay: str,
    question: str,
    answer: str,
    extras: List[Dict[str, str]],
    follow_question: str,
    cards_brief: str,
) -> Dict[str, Any]:
    """当前对话上的额外一问。只有用户明确要求时才写入卡片。"""
    if not is_llm_ready():
        raise ValueError("LLM 未配置，无法继续提问。")
    prior = []
    for item in extras or []:
        if not isinstance(item, dict):
            continue
        q = str(item.get("question") or "").strip()
        a = str(item.get("answer") or "").strip()
        if q:
            prior.append(f"Q：{q}\nA：{a or '（还没有回答）'}")
    if classify_writing_ask(follow_question) == "lookup":
        return chat_lookup(follow_question)
    revising = any(key in (follow_question or "") for key in ("润色", "优化", "改一下", "批改"))
    system = (
        "你在同一轮对话里继续回答。先回答他现在这句话，不要另开一个词表。\n"
        "他在问开头或第一句：第一句只改写题目，不要用 Firstly、To begin with、Initially。\n"
        "他在反驳你：先承认上一轮哪里答错了，再按写作结构回答。不要把他的中文问题翻译成英文。\n"
        "不要输出 JSON，不要说已经新建了卡片。\n"
        + (_OPTIMIZE_GUIDE if revising else "")
    )
    parts = [
        f"题目：{topic}",
        f"本轮问题：\n{question}",
        f"本轮回答：\n{answer}",
        f"已有的额外对话：\n{chr(10).join(prior) or '（没有）'}",
    ]
    if _needs_essay(follow_question):
        parts.append(f"文章卡正文：\n{essay or '（还没有正文）'}")
    parts.append(f"用户现在的额外提问：\n{follow_question}")
    user = "\n\n".join(parts)
    reply = _chat_text([
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ])
    actions: List[Dict[str, Any]] = []
    if _asks_for_cards(follow_question):
        actions = _card_actions_for_followup(
            topic, follow_question, reply, cards_brief,
        )
    return {"answer": reply or "（没有回答）", "actions": actions}


def _asks_for_cards(text: str) -> bool:
    keys = ("知识卡", "单词卡", "短语卡", "句子卡", "新建卡", "创建卡", "写入卡", "加到卡", "做成卡")
    return any(key in (text or "") for key in keys)


def _card_actions_for_followup(
    topic: str, follow_question: str, reply: str, cards_brief: str,
) -> List[Dict[str, Any]]:
    """用户明确要求建卡时，再单独抽出要写入的条目。失败不影响已经生成的回答。"""
    system = (
        "用户明确要求把内容写入卡片。根据他的额外提问和刚生成的回答，给出 actions。"
        "没有要求的卡片类型不要写。优先用已有卡的 card_id。没有合适的卡时 card_id 留空，"
        "title 写短标题，不要用「未命名」。"
        "知识卡按用法拆开，一条一个词或一种说法，answer 不要粘贴整段文章。"
        "只输出 JSON：\n"
        '{"actions":['
        '{"op":"add_knowledge","card_id":"","title":"","question":"","answer":""},'
        '{"op":"add_word","card_id":"","title":"","word":"","definition":""},'
        '{"op":"add_phrase","card_id":"","title":"","phrase":"","meaning":""}'
        "]}"
    )
    user = (
        f"题目：{topic}\n\n"
        f"已有卡片：\n{cards_brief or '（还没有卡片）'}\n\n"
        f"用户的要求：\n{follow_question}\n\n"
        f"刚生成的回答：\n{reply}"
    )
    try:
        data = _chat_json([
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ])
    except Exception:
        return []
    actions = data.get("actions") if isinstance(data.get("actions"), list) else []
    return [item for item in actions if isinstance(item, dict)]


def optimize_essay(mode: str, topic: str, essay: str) -> str:
    """用词优化或逻辑优化。修改稿必须是英文，原因说明用简短中文。"""
    if not is_llm_ready():
        raise ValueError("LLM 未配置，无法优化作文。")
    if mode == "logic":
        task = (
            "做逻辑优化。【顺稿】保留学生的观点和例子，理顺主题句、论证顺序和句间衔接。"
            "【另写】再换一套论证写一段。不要把作文译成中文。"
        )
        change_label = "思路"
    else:
        task = (
            "做用词优化。【顺稿】保留原意和论证，只升级用词，并修正明显搭配错误。"
            "【另写】可以换一套论证。不要把作文译成中文。"
        )
        change_label = "用词"
    system = (
        "你是英语写作导师。修改稿、替换句、替换词必须是英文。"
        "讲解用中文。直接写正文，不要输出 JSON，不要用代码块。"
        "不能只交一篇修改稿，必须按五节写完。\n"
        + _OPTIMIZE_GUIDE
    )
    user = (
        f"题目：{topic}\n\n当前全文：\n{essay}\n\n{task}\n\n"
        f"这一次侧重{change_label}，但【语法】【顺稿】【思路】【另写】【用词】五节都要写。"
        "【用词】里每个偏低级的词至少给三个英文替换。"
    )
    return _chat_text([
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ])


def grade_essay(essay: str, topic: str) -> Dict[str, Any]:
    """雅思式严格批改：评分 + 每段评论 + 逐句优化（含 diff 所需的 original/revised）。

    返回结构：
    {
      "band": 6.5,
      "summary": "总体评语",
      "paragraphs": [{"index": 1, "comment": "该段评论"}],
      "sentences": [{"original": "...", "revised": "..."}]
    }
    """
    if not is_llm_ready():
        raise ValueError("LLM 未配置，无法批改作文。")
    prompt = (
        f"你是雅思写作 Task 2 考官。只按官方四项打分表批改，不要给一个笼统的印象分。\n"
        f"题目: {topic}\n\n"
        f"作文:\n{essay}\n\n"
        "只输出 JSON，不要其它文字：\n"
        "{\n"
        '  "scores": {\n'
        '    "task_response": {"band": 6, "comment": "对照雅思任务回应 6 分：做到了什么；没做到什么"},\n'
        '    "coherence": {"band": 6, "comment": "对照雅思连贯与衔接该分档：做到了什么；没做到什么"},\n'
        '    "lexical": {"band": 6, "comment": "对照雅思词汇资源该分档：做到了什么；没做到什么"},\n'
        '    "grammar": {"band": 6, "comment": "对照雅思语法多样性与准确性该分档：做到了什么；没做到什么"}\n'
        "  },\n"
        '  "summary": "一两句中文总评，不要翻译作文",\n'
        '  "paragraphs": [{"index": 1, "comment": "这段具体缺了什么", "logic": "论证缺了哪一步"}],\n'
        '  "sentences": [{"original": "考生原句，英文原样，含标点", "revised": "修改后的英文句子"}],\n'
        '  "changes": [{"original": "get", "revised": "become", '
        '"reason": "get 偏口语，不适合放在写作"}]\n'
        "}\n"
        "四项 band 只能是 1 到 9 的整数或 .5。comment 必须点名对照的分档，"
        "写明该档要求里做到了哪一条、没做到哪一条。不要只写「还行」「较清晰」。\n"
        "sentences 按顺序覆盖每一个完整英文句子。revised 必须是英文。"
        "已经合适的句子 revised 等于 original。\n"
        "changes 只记录你在 revised 里真正换掉的词或短语，一条一个修改对。"
        "original 是原文，revised 是你采用的那一个写法，不要给备选。"
        "reason 用中文，说明这个原词为什么不适合写作。没有改的词不要写进来。"
        "不要写「逻辑成立」「衔接自然」「句式需要改进」这种套话。"
    )
    return _chat_json([{"role": "user", "content": prompt}])


def normalize_sentence_review(data: Dict[str, Any], sentence: str) -> Dict[str, Any]:
    """把模型返回收成造句检查结果。没给优化句时保留原句。"""
    original = str(sentence or "").strip()
    revised = str((data or {}).get("revised") or "").strip() or original
    return {
        "ok": bool((data or {}).get("ok")),
        "grammar": str((data or {}).get("grammar") or "").strip(),
        "usage": str((data or {}).get("usage") or "").strip(),
        "comment": str((data or {}).get("comment") or "").strip(),
        "revised": revised,
    }


def review_written_sentence(lemma: str, gloss: str, sentence: str) -> Dict[str, Any]:
    """用英语学习角色绑定的模型检查这一句的语法和目标词用法，并给一句优化。"""
    if not is_llm_ready():
        raise ValueError("LLM 未配置，无法检查句子。")
    system = (
        "你在帮用户检查自己写的英语例句。"
        "判断语法是否正确，以及目标词的用法和语境是否合适。"
        "再给一句优化后的英文：保留原意，必须用上目标词，不要换话题。"
        "句子已经清楚、语法对、用法对时，ok 为 true，revised 等于原句。"
        "只输出 JSON："
        '{"ok":true,"grammar":"","usage":"","comment":"","revised":""}'
        "grammar 和 usage 各用一句中文。comment 用一句中文说明改了什么；没改就留空。"
        "revised 必须是英文句子。"
    )
    user = json.dumps(
        {
            "lemma": str(lemma or "").strip(),
            "gloss": str(gloss or "").replace("\n", " ").strip()[:80],
            "sentence": str(sentence or "").strip()[:400],
        },
        ensure_ascii=False,
    )
    data = _loads_model_json(_complete_messages(
        [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        scene="应用单词",
        role_id="sys_english_shakespeare",
    ))
    return normalize_sentence_review(data, sentence)


def grade_app_examples(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """批改应用单词里用户自己写的例句。太简单、用法不当或有语法错误就打回。"""
    if not is_llm_ready():
        raise ValueError("LLM 未配置，无法批改例句。")
    packed = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        lemma = str(item.get("lemma") or "").strip()
        sentences = [str(s).strip() for s in (item.get("sentences") or []) if str(s).strip()]
        if not lemma or not sentences:
            continue
        gloss = str(item.get("gloss") or "").replace("\n", " ").strip()
        packed.append({
            "lemma": lemma,
            "gloss": gloss[:40],
            "sentences": [s[:160] for s in sentences[:8]],
        })
    if not packed:
        return []
    system = (
        "检查每个词的例句。只在过于简单、没用上该词、用法或语境不对、或有语法错误时打回。"
        "清楚且用对了就通过。只输出JSON："
        '{"items":[{"lemma":"","ok":true,"reason":""}]}'
        "不通过时reason用一句中文点明问题。通过时reason为空。"
    )
    user = json.dumps({"words": packed}, ensure_ascii=False)
    data = _loads_model_json(_complete_messages(
        [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        scene="应用单词",
    ))
    raw = data.get("items") if isinstance(data.get("items"), list) else []
    out: List[Dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        out.append({
            "lemma": str(item.get("lemma") or "").strip().lower(),
            "ok": bool(item.get("ok")),
            "reason": str(item.get("reason") or "").strip(),
        })
    return out


def safe_grade_essay(essay: str, topic: str) -> Dict[str, Any]:
    """与 cards 一致：失败时返回 {\"error\": \"...\"} 而非抛异常。"""
    try:
        res = grade_essay(essay, topic)
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}
    if not isinstance(res, dict) or res.get("error"):
        return res
    try:
        from app.apps.english_learning.widgets.essay_diff import criterion_rows, round_overall

        bands = [row["band"] for row in criterion_rows(res) if row["band"] >= 0]
        if len(bands) == 4:
            res["band"] = round_overall(bands)
    except Exception:
        return res
    return res


def format_grade_plain(res: Dict[str, Any]) -> str:
    """Plain-text 批改摘要（写作测试 Tab / 写作块用）。"""
    if not isinstance(res, dict):
        return "批改失败：无效结果"
    if res.get("error"):
        return f"批改失败：{res['error']}"
    lines = [f"【雅思评分 {res.get('band', '')}/9】"]
    summary = str(res.get("summary", "") or "").strip()
    if summary:
        lines.append(summary)
    for p in res.get("paragraphs") or []:
        if isinstance(p, dict):
            lines.append(f"第 {p.get('index', '')} 段：{p.get('comment', '')}")
    for s in (res.get("sentences") or [])[:12]:
        if not isinstance(s, dict):
            continue
        orig = str(s.get("original", "") or "").strip()
        rev = str(s.get("revised", "") or "").strip()
        if orig and rev and orig != rev:
            lines.append(f"改：{orig} → {rev}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 7. 每日新词延伸查找
# ---------------------------------------------------------------------------

def suggest_new_words(topic: str, existing_words: List[str], count: int = 10) -> Dict[str, Any]:
    """根据今日口语/写作题，建议新词延伸查找。

    Returns:
        {
            "topic": "...",
            "suggested_words": [
                {"word": "advance", "reason": "与主题相关", "scenario": "用法场景"}
            ]
        }
    """
    existing_str = ", ".join(existing_words[:50]) if existing_words else "无"
    prompt = (
        f"今日口语/写作主题: {topic}\n"
        f"用户已掌握的单词: {existing_str}\n\n"
        f"请推荐 {count} 个与该主题相关、用户尚未掌握的英文单词（含短语），用于扩展词汇量。\n"
        "只输出 JSON：\n"
        "{\n"
        '  "topic": "主题",\n'
        '  "suggested_words": [\n'
        '    {"word": "单词", "reason": "推荐理由", "scenario": "典型用法场景"}\n'
        "  ]\n"
        "}"
    )
    return _chat_json([{"role": "user", "content": prompt}])
