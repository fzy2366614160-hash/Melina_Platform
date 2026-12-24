"""Code Camp 作用域 AI 调用（不经过 Chat 自由上下文）。"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple

from app.agent.jobs import run_job
from app.code_camp.model import build_l1_quiz_context, build_l2_context

COACH_SYSTEM = """你是 Code Camp 编程教练（code_camp_coach）。
规则：
1. 强结构化输出，禁止闲聊与跨知识点扩展。
2. 必须严格基于用户提供的 L1/L2 上下文作答，不得引入上下文外 API 或概念。
3. 代码必须语法正确、可运行，风格简洁。
4. 输出格式严格遵守用户指令中的 JSON/Markdown 要求。"""


class CodeCampAiService:
    def __init__(self, llm_repo) -> None:
        self._llm_repo = llm_repo

    def _call(
        self,
        user_prompt: str,
        *,
        max_tokens: int = 2000,
        system: str = COACH_SYSTEM,
        scene: str = "代码训练营",
    ) -> Tuple[str, Dict[str, Any]]:
        result = run_job(
            self._llm_repo,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user_prompt},
            ],
            scene=scene,
            temperature=0.3,
            max_tokens=max_tokens,
        )
        if not result.get("ok"):
            raise RuntimeError(str(result.get("error") or "未配置可用模型 API Key"))
        usage = result.get("usage") if isinstance(result.get("usage"), dict) else {}
        return str(result.get("text") or ""), usage

    def generate_code(
        self,
        workspace: Dict[str, Any],
        *,
        l1_id: str,
        l2_id: str,
        block_index: int,
        hint: str = "",
        language: str = "",
    ) -> Tuple[str, Dict[str, Any]]:
        ctx = build_l2_context(workspace, l1_id, l2_id, block_index=block_index, include_text_above=True)
        lang = (language or "").strip()
        if not lang:
            l1 = workspace.get("l1_blocks")
            for items in (l1 or {}).values() if isinstance(l1, dict) else []:
                if not isinstance(items, list):
                    continue
                for b in items:
                    if isinstance(b, dict) and str(b.get("block_id") or "") == l1_id:
                        lang = str(b.get("language") or "python")
                        break
            lang = lang or "python"
        extra = f"\n\n用户补充：{hint}" if hint.strip() else ""
        prompt = (
            f"基于以下 L2 上下文（含上方 text blocks 与当前 code block），生成或完善代码。\n"
            f"只输出纯代码，不要 markdown 围栏，不要解释。\n"
            f"编程语言：{lang}\n\n{ctx}{extra}"
        )
        code, stats = self._call(prompt, max_tokens=1500)
        code = _strip_code_fence(code)
        return code, stats

    def explain_code(
        self,
        workspace: Dict[str, Any],
        *,
        l1_id: str,
        l2_id: str,
        block_index: int,
        language: str = "",
        code: Optional[str] = None,
    ) -> Tuple[str, Dict[str, Any]]:
        l2 = build_l2_context(
            workspace,
            l1_id,
            l2_id,
            block_index=block_index,
            include_text_above=False,
            code_override=code,
        )
        lang = (language or "").strip()
        lang_line = f"编程语言：{lang}\n" if lang else ""
        prompt = (
            f"{lang_line}仅基于以下当前 code block 上下文，逐行讲解代码含义。\n"
            "输出简洁中文，可使用 bullet 列表。\n\n"
            f"{l2}"
        )
        return self._call(prompt, max_tokens=2000)

    def ask_code(
        self,
        workspace: Dict[str, Any],
        *,
        l1_id: str,
        l2_id: str,
        block_index: int,
        question: str,
        language: str = "",
        code: Optional[str] = None,
    ) -> Tuple[str, Dict[str, Any]]:
        ctx = build_l2_context(
            workspace,
            l1_id,
            l2_id,
            block_index=block_index,
            include_text_above=False,
            code_override=code,
        )
        lang = (language or "").strip()
        lang_line = f"编程语言：{lang}\n" if lang else ""
        prompt = (
            f"{lang_line}基于以下 L2 + 当前 code block 上下文回答问题。禁止引入上下文外知识。\n\n"
            f"问题：{question.strip()}\n\n{ctx}"
        )
        return self._call(prompt, max_tokens=1500)

    def generate_quiz(
        self,
        workspace: Dict[str, Any],
        *,
        l1_id: str,
        count: int = 3,
        quiz_types: Optional[List[str]] = None,
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        ctx = build_l1_quiz_context(workspace, l1_id)
        types = quiz_types or ["theory", "write", "fill_code", "debug", "output_predict"]
        type_hint = "、".join(types)
        prompt = (
            f"基于以下知识篇章和其中的知识块，生成 {count} 道练习。\n"
            f"题型从以下选择：{type_hint}。\n"
            "至少一道 quiz_type 为 write：题干让学生写一小段程序，code_snippet 只给骨架，不要给答案。\n"
            "不要整组都是 output_predict。\n"
            "严格输出 JSON 数组，每项字段：\n"
            '- "quiz_type": 题型\n'
            '- "question": 题干\n'
            '- "code_snippet": 代码片段（无则空字符串）\n'
            '- "answer": null（无答案模式）\n'
            "不要输出其它文字。\n\n"
            f"{ctx}"
        )
        raw, stats = self._call(prompt, max_tokens=3000)
        items = _parse_quiz_json(raw)
        if not items:
            raise RuntimeError("模型未返回有效 JSON 题目数组")
        picked = items[:count]
        if not any(str(item.get("quiz_type") or "") in ("write", "fill_code", "debug") for item in picked):
            raise RuntimeError("题目里没有能写的代码题")
        return picked, stats


PRACTICE_COACH_SYSTEM = """你是代码训练营的陪练，对着一道算法题或场景题说话。
规则：
1. 讲解用中文，代码保持原样。
2. 只根据给出的题面、学生代码和光标位置说话。
3. 思路提示只推进一步，指出该用的数据结构或这一行在判断什么，不贴完整实现。
4. 代码查看只判断思路有没有走偏、有没有语法问题。不要改写函数，不要给可以替换进去的实现。
5. 用户在提问里明确要答案时再给函数体，并说明不变量。代码查看永远不给函数体。
6. 变式题只给题面、函数签名和两组输入输出，不给实现。
7. 批改只根据自测输出解释失败原因，不把通过的用例再出一遍。"""


class PracticeCoach:
    """随问随答、光标提示、变式题、自测评语。不写题库文件。"""

    def __init__(self, ai: CodeCampAiService) -> None:
        self._ai = ai

    def reply(self, *, mode: str, context: str, question: str = "") -> Tuple[str, Dict[str, Any]]:
        kind = str(mode or "ask").strip()
        task = {
            "hint": "只给思路：这一步该用什么数据结构、在判断什么。不要写出可以粘贴的函数体。",
            "review": "只做代码查看。判断当前写法是否偏离题意，并指出语法问题。不要改写函数，不要给出完整实现，不要说已经改好了。",
            "variant": "出一道同一考点的变式题。写题面、函数签名、两组输入输出。不要给实现。",
            "comment": "下面是自测输出。指出失败用例错在哪。函数体还是 pass 时，只说还没开始写，不要直接给答案。",
        }.get(kind, "回答这个问题。不要主动贴出完整实现，除非用户明确要答案。")
        extra = f"\n\n用户说：{question.strip()}" if str(question or "").strip() else ""
        prompt = f"{task}{extra}\n\n{context}"
        return self._ai._call(
            prompt,
            max_tokens=1600,
            system=PRACTICE_COACH_SYSTEM,
            scene="代码训练营-练习",
        )

    def daily_note(self, tasks: List[Dict[str, Any]]) -> str:
        lines = [_task_line(task) for task in tasks[:8]]
        prompt = (
            "给学生写今天的训练嘱托，80到140字。"
            "说明先做哪一道、各自在练什么判断。"
            "不要给函数实现，不要贴代码。\n\n" + "\n".join(lines)
        )
        text, _stats = self._ai._call(
            prompt,
            max_tokens=400,
            system=PRACTICE_COACH_SYSTEM,
            scene="代码训练营-今日嘱托",
        )
        return text.strip()

    def home_reply(
        self,
        *,
        question: str,
        tasks: List[Dict[str, Any]],
        history: List[Dict[str, Any]],
    ) -> str:
        lines = [_task_line(task) for task in tasks[:8]] or ["今天还没有抽出题目。"]
        prior = []
        for item in history[-8:]:
            if not isinstance(item, dict):
                continue
            who = "教练" if str(item.get("role") or "") == "coach" else "学生"
            prior.append(f"{who}：{str(item.get('text') or '')[:400]}")
        prompt = (
            "你在代码训练营首页和学生说话。可以讲今天先做哪道、卡在哪一类判断。"
            "不要主动贴出完整函数实现，除非学生明确要答案。\n\n"
            "今天的题：\n" + "\n".join(lines) + "\n\n"
            + ("刚才的对话：\n" + "\n".join(prior) + "\n\n" if prior else "")
            + f"学生现在说：{str(question or '').strip()}"
        )
        text, _stats = self._ai._call(
            prompt,
            max_tokens=800,
            system=PRACTICE_COACH_SYSTEM,
            scene="代码训练营-首页",
        )
        return text.strip()

    def draft_variant(self, *, context: str, topic: str) -> Dict[str, Any]:
        """变式要能落成一道题，所以只收 JSON，不收讲解。"""
        keep = topic.strip() or "场景练习"
        prompt = (
            "出一道同一考点的变式。只输出一个 JSON 对象，不要其它文字。\n"
            "字段：title，grade（简单、中等或困难），fn_name，params（参数名数组），"
            "statement（题面，至少 40 字，不要写函数实现），topic，"
            "cases 给 10 个。多数要偏，专门卡空输入、单元素、两端边界、相等、负数和 off-by-one。"
            "每项 args 数组和 want，值只能是数字、字符串、布尔、null、数组。\n"
            f"topic 必须包含「{keep}」。\n\n"
            f"{context}"
        )
        raw, _stats = self._ai._call(
            prompt,
            max_tokens=1600,
            system="你只输出 JSON 对象。不要给实现代码。",
            scene="代码训练营-变式",
        )
        data = _parse_object(raw)
        if not isinstance(data, dict):
            raise RuntimeError("变式没有返回题目")
        return data

    def draft_edge_cases(self, *, statement: str, signature: str, existing: str, need: int) -> Dict[str, Any]:
        """补的是题面推出的正确答案，不看学生写的函数。"""
        prompt = (
            f"这道题还差 {need} 个自测，补满到 10 个。只输出 JSON："
            '{"cases": [{"args": [], "want": null}]}。\n'
            "新用例要偏，专门看细节疏漏：空输入、只有一个元素、目标刚好在最左或最右、"
            "重复边界、负数、最小最大、区间不收缩就会错的位置。不要和已有用例重复。\n"
            "want 按题面计算，不要写函数实现。args 和 want 只能是数字、字符串、布尔、null、数组。\n\n"
            f"函数：{signature or '见题面'}\n\n题面：\n{statement[:2500]}\n\n已有用例：\n{existing[:2000]}"
        )
        raw, _stats = self._ai._call(
            prompt,
            max_tokens=2200,
            system="你只输出 JSON 对象。用例的期望值必须符合题面。",
            scene="代码训练营-补用例",
        )
        data = _parse_object(raw)
        if not isinstance(data, dict) or not isinstance(data.get("cases"), list):
            raise RuntimeError("没有得到可追加的用例")
        return data


def _task_line(task: Dict[str, Any]) -> str:
    pillar = "场景" if str(task.get("pillar") or "") == "scenario" else "算法"
    title = str(task.get("title") or task.get("path") or "未命名")
    module = str(task.get("module") or "")
    return f"- {pillar}《{title}》{('，' + module) if module else ''}"


def _strip_code_fence(text: str) -> str:
    s = text.strip()
    m = re.match(r"^```[\w]*\n([\s\S]*?)```$", s)
    if m:
        return m.group(1).strip()
    return s


def _parse_object(raw: str) -> Dict[str, Any]:
    text = _strip_code_fence(raw)
    match = re.search(r"\{[\s\S]*\}", text)
    if match:
        text = match.group(0)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _parse_quiz_json(raw: str) -> List[Dict[str, Any]]:
    s = raw.strip()
    m = re.search(r"\[[\s\S]*\]", s)
    if m:
        s = m.group(0)
    try:
        data = json.loads(s)
    except json.JSONDecodeError:
        return []
    if not isinstance(data, list):
        return []
    out: List[Dict[str, Any]] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        out.append(
            {
                "quiz_type": str(item.get("quiz_type") or "theory"),
                "question": str(item.get("question") or ""),
                "code_snippet": str(item.get("code_snippet") or ""),
                "answer": item.get("answer"),
            }
        )
    return out
