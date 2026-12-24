"""LLM / Agent 输出统一预处理。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional

from app.common.rich_document.types import PREPROCESS_VERSION, InputFormat
from app.common.rich_document.utils import (
    collapse_blank_lines,
    looks_like_plaintext,
    normalize_newlines,
    repair_fences,
    strip_bom,
    strip_zero_width,
    unwrap_plain_fence,
)

_THINK_TAGS = (
    "think",
    "redacted_thinking",
    "reasoning",
    "analysis",
    "reflection",
)
_TOOL_TAGS = (
    "tool",
    "tool_call",
    "function_call",
    "invoke",
    "tool_result",
    "function_response",
)
_CALLOUT_TYPES = ("note", "tip", "warning", "important", "caution")
_GITHUB_ALERT = re.compile(
    r"^>\s*\[!([A-Za-z]+)\]\s*(?:\n((?:>\s?.*(?:\n|$))*)|$)",
    re.MULTILINE,
)
_CALLOUT_FENCE = re.compile(
    r"^:::(?P<kind>note|tip|warning|important|caution)\s*\n(?P<body>[\s\S]*?)\n:::\s*$",
    re.MULTILINE,
)
_LATEX_DISPLAY = re.compile(r"(?<!\$)\$\$([\s\S]+?)\$\$(?!\$)")


@dataclass
class PreprocessResult:
    text: str
    input_format: InputFormat
    warnings: List[str] = field(default_factory=list)
    preprocess_version: str = PREPROCESS_VERSION


class PreProcessor:
    """输入归一 + PlainText 优先识别 + 模型特殊标签提取。"""

    def run(self, raw: str, *, input_format: Optional[str] = None) -> PreprocessResult:
        warnings: List[str] = []
        text = strip_zero_width(strip_bom(normalize_newlines(raw)))

        text, tag_warnings = self._extract_special_tags(text)
        warnings.extend(tag_warnings)

        text, callout_warnings = self._normalize_callouts(text)
        warnings.extend(callout_warnings)

        text, alert_warnings = self._normalize_github_alerts(text)
        warnings.extend(alert_warnings)

        text, latex_warnings = self._normalize_latex_display(text)
        warnings.extend(latex_warnings)

        explicit = self._resolve_explicit_format(text, input_format)
        if explicit is not None:
            fmt = explicit
            if fmt == InputFormat.PLAIN:
                unwrapped = unwrap_plain_fence(text)
                if unwrapped is not None:
                    text = unwrapped
        else:
            fmt = InputFormat.PLAIN if looks_like_plaintext(text) else InputFormat.MARKDOWN

        text, fence_warnings = repair_fences(text)
        warnings.extend(fence_warnings)

        if fmt == InputFormat.MARKDOWN:
            text = collapse_blank_lines(text, max_consecutive=2)
        else:
            text = text.strip("\n")

        return PreprocessResult(
            text=text,
            input_format=fmt,
            warnings=warnings,
        )

    def _resolve_explicit_format(
        self, text: str, input_format: Optional[str]
    ) -> Optional[InputFormat]:
        if input_format:
            key = str(input_format).strip().lower()
            for fmt in InputFormat:
                if fmt.value == key:
                    return fmt
        stripped = text.lstrip()
        if stripped.startswith("```plain") or stripped.startswith("```text"):
            return InputFormat.PLAIN
        if stripped.startswith(":::plain"):
            return InputFormat.PLAIN
        return None

    def _extract_special_tags(self, text: str) -> tuple[str, List[str]]:
        warnings: List[str] = []
        out = text
        for tag in _THINK_TAGS:
            pattern = re.compile(rf"<{tag}>([\s\S]*?)</{tag}>", re.IGNORECASE)
            if pattern.search(out):
                warnings.append(f"converted <{tag}> to fenced think block")
                out = pattern.sub(lambda m: f"```think\n{m.group(1).strip()}\n```", out)
        for tag in _TOOL_TAGS:
            pattern = re.compile(rf"<{tag}>([\s\S]*?)</{tag}>", re.IGNORECASE)
            if pattern.search(out):
                fence_lang = "tool"
                if tag in ("tool_result", "function_response"):
                    fence_lang = "json"
                warnings.append(f"converted <{tag}> to fenced {fence_lang} block")
                out = pattern.sub(
                    lambda m, lang=fence_lang: f"```{lang}\n{m.group(1).strip()}\n```",
                    out,
                )
        return out, warnings

    def _normalize_callouts(self, text: str) -> tuple[str, List[str]]:
        warnings: List[str] = []

        def _repl(m: re.Match[str]) -> str:
            kind = m.group("kind").lower()
            body = m.group("body").strip("\n")
            warnings.append(f"converted :::{kind} to callout fence")
            return f"```callout-{kind}\n{body}\n```"

        out = _CALLOUT_FENCE.sub(_repl, text)
        return out, warnings

    def _normalize_github_alerts(self, text: str) -> tuple[str, List[str]]:
        warnings: List[str] = []

        def _repl(m: re.Match[str]) -> str:
            kind = m.group(1).lower()
            if kind not in _CALLOUT_TYPES:
                kind = "note"
            body_lines: List[str] = []
            block = m.group(2) or ""
            for line in block.splitlines():
                body_lines.append(re.sub(r"^>\s?", "", line))
            body = "\n".join(body_lines).strip("\n")
            warnings.append(f"converted GitHub alert [{kind}] to callout fence")
            return f"```callout-{kind}\n{body}\n```"

        out = _GITHUB_ALERT.sub(_repl, text)
        return out, warnings

    def _normalize_latex_display(self, text: str) -> tuple[str, List[str]]:
        warnings: List[str] = []

        def _repl(m: re.Match[str]) -> str:
            body = m.group(1).strip("\n")
            warnings.append("converted $$ latex to fenced latex block")
            return f"\n\n```latex\n{body}\n```\n\n"

        out = _LATEX_DISPLAY.sub(_repl, text)
        return out, warnings
