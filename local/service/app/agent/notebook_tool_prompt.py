"""记录本 MCP 工具参数规范（注入系统提示，减少模型传参错误）。"""

from __future__ import annotations

NOTEBOOK_TOOL_PARAM_RULES = """【记录本工具 · 参数规范（违反会导致 ok:false，须修正后重试）】
1. mcp_notebook_* 在对话开始时即可调用；load_skill 仅补充工作流文字，不会解锁或关闭工具。
2. 工具返回 {"ok":false,"error":"..."} 时：根据 error 改参数并再次调用，禁止向用户声称「工具不可用」。
3. mcp_notebook_create_folder：必填 title（文件夹显示名）。勿用 name。可选 parent_id（省略=当前作用域文件夹）。
4. mcp_notebook_create_document：必填 title；批量建库时每次调用都要带 content（Markdown 正文）。可选 parent_id。
5. mcp_notebook_list：可选 folder_id、max_depth；默认列出当前作用域。
6. mcp_notebook_read：读子目录文档须传 node_id（nbf_*）；省略 node_id 仅当用户已打开该文稿。
7. mcp_notebook_write_document：必填 node_id、content；mode 为 replace 或 append。
8. mcp_notebook_rename_node：必填 node_id、title（勿用 name）。
9. mcp_notebook_delete_node：必填 node_id，且 confirm 必须为 true。
10. mcp_notebook_propose_edit：仅已打开文稿；必填 summary、replacements[{old_text,new_text}]。

调用示例（JSON）：
- create_folder: {"title":"子目录名"}
- create_document: {"title":"01-入门","content":"# 标题\\n\\n正文…"}
- 连续建 5 篇：调用 5 次 create_document，每次不同的 title 与 content。"""

NOTEBOOK_TOOL_RETRY_ON_ERROR = (
    "上一条 mcp_notebook_* 工具返回了 ok:false。请阅读 error 字段，按【记录本工具参数规范】修正参数后立即重试；"
    "批量建文档用 create_document(title+content)，不要用 name 代替 title；禁止改用粘贴 Markdown 降级。"
)

# OpenAI function schema 字段说明（tool 定义共用）
SCHEMA_TITLE_FOLDER = "文件夹显示名称（必填）。使用字段名 title，禁止使用 name。"
SCHEMA_TITLE_DOC = "文档标题（必填）。使用字段名 title，禁止使用 name。"
SCHEMA_CONTENT = "文档初始正文，建议 Markdown 纯文本（批量建库时必填）。"
SCHEMA_PARENT_ID = "父文件夹 node id（nbd_*）；省略则默认为当前作用域文件夹。"
SCHEMA_NODE_ID = "节点 id：文档 nbf_*，文件夹 nbd_*。"
