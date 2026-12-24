"""Chat 深色主题 — 对齐文档 Agent 对话面板。"""

from app.common.rich_document.themes.base import ThemeTokens
from app.common.typography import FONT_BODY

CHAT_DARK = ThemeTokens(
    name="chat_dark",
    text="#E2E8F0",
    muted="#94A3B8",
    code_bg="#0f172a",
    code_border="#2A3446",
    code_header_bg="#1e293b",
    code_text="#e2e8f0",
    table_border="#2A3446",
    table_header_bg="#1e293b",
    table_cell_bg="#0f172a",
    quote_border="#475569",
    quote_bg="#1e293b",
    hr_color="#2A3446",
    link="#93c5fd",
    inline_code_bg="rgba(127,127,127,.15)",
    font_family="Microsoft YaHei UI",
    font_mono="Consolas,Monaco,monospace",
    font_size=FONT_BODY,
    line_height=1.65,
    paragraph_margin=4,
)
