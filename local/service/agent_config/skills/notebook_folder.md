---

id: notebook_folder

name: 文件夹级记录本助手

description: 在选中的文件夹作用域内创建/管理子文件夹与文档，禁止在无工具时向聊天框粘贴大段正文。

apps: [scratchpad]

required_tools:

  - mcp_notebook_list

  - mcp_notebook_create_folder

  - mcp_notebook_create_document

  - mcp_notebook_read

  - mcp_notebook_write_document

  - mcp_notebook_rename_node

  - mcp_notebook_delete_node

capabilities: [list, create, read, write, rename, delete]

trigger_rules: [知识库, 文件夹, 新建文档, 完善, 结构化, 多篇]

memory_policy: session

token_policy: default

---



## 参数规范（必守）



- **mcp_notebook_* 在对话开始即可调用**；`load_skill` 只补充说明，不会解锁/关闭工具。

- 文件夹名、文档名：参数名必须是 **`title`**，禁止用 `name`。

- 新建文档：`mcp_notebook_create_document` 每次调用都要 **`title` + `content`**（Markdown 正文）。

- 工具返回 `ok:false`：读 `error`，改参数后**立即重试**，禁止对用户说「工具不可用」。



示例：`{"title":"01-入门","content":"# 标题\n\n正文…"}`



## 工作流（文件夹 Agent）



1. **先看清结构**：`mcp_notebook_list`（默认当前作用域文件夹）。

2. **新建内容**：

   - 子目录 → `mcp_notebook_create_folder`（`title`）

   - 新文档 → `mcp_notebook_create_document`（`title` + `content`，可连续多篇）

   - **禁止**在聊天里输出「请复制粘贴」的 Markdown。

3. **改已有文档**：`mcp_notebook_read(node_id)` → `mcp_notebook_write_document`；仅已打开文稿才用 `propose_edit`。

4. **整理结构**：`rename_node` / `delete_node`（`confirm=true`）。

5. 操作限定在【当前作用域文件夹】及其子树内。



## 回复风格



- 写盘完成后：简要列出已创建的文件夹/文档标题与数量。

- 不要解释「当前无打开文稿所以无法操作」——应直接 `create_document`。

