"""调用大模型按固定 JSON 结构生成学习卡片扩展信息。"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from app.common.llm_client import LlmClient

VOCAB_ENTRY_SYSTEM_PROMPT = """你是英语学习词典助手。用户会给你一个英文单词（或短语）。请为该词条生成结构化学习材料。

【硬性要求】
1. 只输出一段合法 JSON，不要 Markdown 代码块、不要前后说明文字、不要注释。
2. JSON 必须是 UTF-8 可解析的单个对象，键名使用英文 snake_case，与下方 schema 完全一致。
3. 所有字符串用双引号；数组为空时用 []，对象无内容时用 {}。
4. 音标使用 IPA，分别给出美式、英式（若不确定可标 "unknown" 并简短说明放在 notes 里，仍保持合法 JSON）。
5. 释义最多 3 个，必须按常用程度排序（最常用在前）。
6. 每个释义必须给 2 个例句（英文 + 中文）。
7. 同义词最多 5 个，只给词与辨析，不生成它们的完整卡片信息。
8. 易混词必须给 3 个，每个给 1 句区别说明（中文）。
9. 写作替换要给“短语级”替换，例如 make progress -> advance。
10. 若用户输入不是有效英文词（如乱码、纯符号），仍输出 JSON，word 填用户原文，notes 说明无法解析，其它字段尽量给空结构。

【输出 JSON Schema（字段说明）】
{
  "word": "string，lemma，小写优先",
  "phonetic_us": "string，美式 IPA",
  "phonetic_uk": "string，英式 IPA",
  "meanings": [
    {
      "pos": "string 词性",
      "definition_zh": "string 中文释义",
      "oxford_en": "string 对应义项的牛津风格英文解释",
      "frequency_rank": "number，从 1 开始，越小越常用",
      "examples": [
        { "en": "string", "zh": "string" },
        { "en": "string", "zh": "string" }
      ]
    }
  ],
  "synonyms": [
    { "term": "string", "gloss": "string 与主词差异（中文）" }
  ],
  "confusing_words": [
    { "term": "string", "difference": "string 与主词区别说明（中文）" }
  ],
  "writing_replacements": [
    { "from": "string 短语/表达", "to": "string 更优替换", "note": "string 可选说明" }
  ],
  "notes": "string 补充说明；无则空字符串"
}

【示例 — 用户输入：progress】
{
  "word": "progress",
  "phonetic_us": "ˈprɑːɡres",
  "phonetic_uk": "ˈprəʊɡres",
  "meanings": [
    {
      "pos": "n.",
      "definition_zh": "进步；进展",
      "oxford_en": "the process of improving or developing, or of getting closer to achieving or completing something",
      "frequency_rank": 1,
      "examples": [
        { "en": "We made significant progress in the project.", "zh": "我们在项目中取得了显著进展。" },
        { "en": "Her progress in writing is impressive.", "zh": "她在写作方面的进步令人印象深刻。" }
      ]
    },
    {
      "pos": "v.",
      "definition_zh": "取得进展；推进",
      "oxford_en": "to develop to a more advanced stage; to move forward and improve",
      "frequency_rank": 2,
      "examples": [
        { "en": "The talks progressed quickly after lunch.", "zh": "午饭后会谈推进得很快。" },
        { "en": "He is progressing toward his goals.", "zh": "他正朝着目标稳步前进。" }
      ]
    }
  ],
  "synonyms": [
    { "term": "advance", "gloss": "更强调向前推进，书面常用" },
    { "term": "improve", "gloss": "更强调质量变好" }
  ],
  "confusing_words": [
    { "term": "process", "difference": "process 是“过程”，progress 是“进展”" },
    { "term": "proceed", "difference": "proceed 表示“继续进行”，不等于“取得进步”" },
    { "term": "development", "difference": "development 偏“发展过程”，progress 偏“进步结果”" }
  ],
  "writing_replacements": [
    { "from": "make progress", "to": "advance", "note": "更简洁书面" },
    { "from": "get better", "to": "improve", "note": "学术语体更合适" }
  ],
  "notes": ""
}

【你的任务】
当用户发送下一个单词时，严格按上述 schema 输出且仅输出 JSON。"""


def strip_json_fences(text: str) -> str:
    s = text.strip()
    if not s.startswith("```"):
        return s
    lines = s.split("\n")
    if lines and lines[0].strip().startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]
    return "\n".join(lines).strip()


def _first_json_object(text: str) -> Optional[str]:
    """若模型输出前后有杂质，尝试截取第一个 { ... } 对象。"""
    t = strip_json_fences(text)
    start = t.find("{")
    if start < 0:
        return None
    depth = 0
    for i in range(start, len(t)):
        if t[i] == "{":
            depth += 1
        elif t[i] == "}":
            depth -= 1
            if depth == 0:
                return t[start : i + 1]
    return None


def parse_vocab_json_response(content: str) -> Dict[str, Any]:
    raw = strip_json_fences(content)
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        blob = _first_json_object(content)
        if blob:
            return json.loads(blob)
        raise


def fetch_vocab_json_for_lemma(
    lemma: str,
    *,
    api_key: str,
    base_url: str,
    model: str,
    temperature: float = 0.35,
) -> Dict[str, Any]:
    lemma = lemma.strip()
    if not lemma:
        raise ValueError("单词为空")
    if not str(api_key).strip():
        raise ValueError("未配置 API Key")
    from app.common.agent.job_client import backend_unreachable, run_job_text

    messages = [
        {"role": "system", "content": VOCAB_ENTRY_SYSTEM_PROMPT},
        {"role": "user", "content": lemma},
    ]
    try:
        content = run_job_text(messages, scene="英语词条", temperature=float(temperature))
        if not content:
            raise ValueError("模型返回空内容")
        return parse_vocab_json_response(content)
    except RuntimeError as exc:
        if not backend_unreachable(exc):
            raise
    client = LlmClient(
        api_key=str(api_key).strip(),
        base_url=str(base_url or "").strip() or "https://api.openai.com/v1",
        model=str(model or "gpt-4o-mini").strip(),
        temperature=float(temperature),
    )
    messages = [
        {"role": "system", "content": VOCAB_ENTRY_SYSTEM_PROMPT},
        {"role": "user", "content": lemma},
    ]
    resp = client.chat(messages=messages, tools=None)
    content = (resp.choices[0].message.content or "").strip()
    if not content:
        raise ValueError("模型返回空内容")
    return parse_vocab_json_response(content)


def apply_llm_vocab_json(word: Dict[str, Any], data: Dict[str, Any], *, replace_lists: bool = True) -> None:
    """将模型 JSON 合并到学习卡片词条（就地修改）。"""
    w = str(data.get("word") or "").strip()
    if w:
        word["lemma"] = w[:120]

    uk = str(data.get("phonetic_uk") or "").strip()
    us = str(data.get("phonetic_us") or "").strip()
    if uk and uk.lower() != "unknown":
        word["phonetic_uk"] = uk[:96]
    if us and us.lower() != "unknown":
        word["phonetic_us"] = us[:96]

    meanings_out: List[Dict[str, Any]] = []
    for item in data.get("meanings") or []:
        if not isinstance(item, dict):
            continue
        pos = str(item.get("pos", "") or "").strip()
        definition = str(item.get("definition_zh", "") or "").strip()
        oxford = str(item.get("oxford_en", "") or "").strip()
        rank = int(item.get("frequency_rank", 0) or 0)
        examples_out: List[Dict[str, str]] = []
        for ex in item.get("examples") or []:
            if not isinstance(ex, dict):
                continue
            en = str(ex.get("en", "") or "").strip()
            zh = str(ex.get("zh", "") or "").strip()
            if en or zh:
                examples_out.append({"id": "", "en": en, "zh": zh})
        examples_out = examples_out[:2]
        if pos or definition:
            meanings_out.append(
                {
                    "id": "",
                    "pos": pos,
                    "definition": definition,
                    "oxford": oxford,
                    "frequency_rank": rank if rank > 0 else (len(meanings_out) + 1),
                    "examples": examples_out,
                }
            )
    meanings_out = sorted(meanings_out, key=lambda x: int(x.get("frequency_rank", 9999) or 9999))[:3]
    for m in meanings_out:
        if not str(m.get("id", "")).strip():
            m["id"] = f"m_{word.get('id','w')}_{len(str(m.get('definition','')))}_{len(m.get('examples') or [])}"
        exs = m.get("examples") if isinstance(m.get("examples"), list) else []
        cleaned_ex = []
        for ex in exs:
            if not isinstance(ex, dict):
                continue
            cleaned_ex.append(
                {
                    "id": str(ex.get("id") or "") or f"ex_{len(cleaned_ex)+1}",
                    "en": str(ex.get("en", "") or "").strip(),
                    "zh": str(ex.get("zh", "") or "").strip(),
                }
            )
        m["examples"] = cleaned_ex[:2]
    if meanings_out:
        if replace_lists:
            word["meanings"] = meanings_out
        else:
            word.setdefault("meanings", [])
            if isinstance(word["meanings"], list):
                word["meanings"].extend(meanings_out)

    poses = [str(m.get("pos", "")).strip() for m in (word.get("meanings") or []) if isinstance(m, dict)]
    poses = [p for p in poses if p]
    word["pos_summary"] = " / ".join(list(dict.fromkeys(poses))[:4])

    syn_out: List[Dict[str, str]] = []
    for item in data.get("synonyms") or []:
        if not isinstance(item, dict):
            continue
        term = str(item.get("term", "") or "").strip()
        note = str(item.get("gloss", "") or "").strip()
        if term:
            syn_out.append({"word_id": "", "term": term, "note": note})
    syn_out = syn_out[:5]
    if syn_out:
        if replace_lists:
            word["synonym_refs"] = syn_out
        else:
            word.setdefault("synonym_refs", [])
            if isinstance(word["synonym_refs"], list):
                word["synonym_refs"].extend(syn_out)

    confusing_out: List[Dict[str, str]] = []
    for item in data.get("confusing_words") or []:
        if not isinstance(item, dict):
            continue
        term = str(item.get("term", "") or "").strip()
        note = str(item.get("difference", "") or "").strip()
        if term:
            confusing_out.append({"word_id": "", "term": term, "note": note})
    confusing_out = confusing_out[:3]
    if confusing_out:
        if replace_lists:
            word["confusing_refs"] = confusing_out
        else:
            word.setdefault("confusing_refs", [])
            if isinstance(word["confusing_refs"], list):
                word["confusing_refs"].extend(confusing_out)

    wr_out: List[Dict[str, str]] = []
    for item in data.get("writing_replacements") or []:
        if not isinstance(item, dict):
            continue
        frm = str(item.get("from", "") or "").strip()
        to = str(item.get("to", "") or "").strip()
        note = str(item.get("note", "") or "").strip()
        if frm and to:
            wr_out.append({"from": frm, "to": to, "note": note})
    if wr_out:
        if replace_lists:
            word["writing_replacements"] = wr_out
        else:
            word.setdefault("writing_replacements", [])
            if isinstance(word["writing_replacements"], list):
                word["writing_replacements"].extend(wr_out)

    extra_notes: List[str] = []
    n_llm = str(data.get("notes", "") or "").strip()
    if n_llm:
        extra_notes.append(n_llm)
    if extra_notes:
        prev = str(word.get("notes") or "").strip()
        block = "\n".join(extra_notes)
        word["notes"] = (prev + "\n\n" + block).strip() if prev else block
