# Task 019: Knowledge HTML 加载

**Wave:** W2 | **Issues:** EDITOR-03,04,08 | **Patterns:** P4,P2

## 目标

load_html_from_storage；统一 HTML。

## 必读

- `.cursor/rules/pyside-ui.mdc`
- Skill: `references/rich-text.md`

## 涉及文件

`knowledge_app_window.py`, `knowledge_tools.py`

## 现状（关键证据）

setHtml 直连。

## 分步改法

1. load 路径
2. agent HTML 写入

## 不要做什么

不改 tree

## 验收

图片卡片正常

## 影响面

knowledge
