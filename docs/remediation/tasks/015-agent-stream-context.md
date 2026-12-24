# Task 015: Agent 流式与 context

**Wave:** W1 | **Issues:** AGENT-01..08 | **Patterns:** P1,P6,P12

## 目标

stream + cancel + document_context 远端 + 增量渲染 + import fix。

## 必读

- `.cursor/rules/pyside-arch.mdc`
- Skill: `references/agent-chat.md`

## 涉及文件

`main_window.py`, `service.py`, `client.py`, `layer_builder.py`

## 现状（关键证据）

setHtml 全量；context 丢失；无 stream。

## 分步改法

1. fix WebSearchMcpRuntime
2. client 传 context
3. stream + stop
4. 增量 render

## 不要做什么

不要第三套 chat HTML

## 验收

token 增量；开文档远端知正文；Stop 有效

## 影响面

shell agent
