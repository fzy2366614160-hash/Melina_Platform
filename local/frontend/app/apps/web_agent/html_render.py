"""网页 Agent HTML 渲染辅助。"""

from __future__ import annotations

import re
from html import escape


def format_html_for_display(html: str, fallback_text: str = "") -> str:
    if not (html or "").strip():
        return f"<pre style='white-space:pre-wrap;color:#e6edf3;'>{escape(fallback_text)}</pre>"
    cleaned = re.sub(r"<script[^>]*>.*?</script>", "", html, flags=re.I | re.S)
    cleaned = re.sub(r"on\w+\s*=\s*['\"][^'\"]*['\"]", "", cleaned, flags=re.I)
    return cleaned
