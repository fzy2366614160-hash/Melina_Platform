# Task 018: RichDocument 18px

**Wave:** W2 | **Issues:** EDITOR-02 | **Patterns:** P2

## 目标

DOCUMENT_DARK.font_size = 18。

## 必读

- `.cursor/rules/pyside-ui.mdc`
- Skill: `references/rich-text.md`

## 涉及文件

`rich_document/themes/document_dark.py`

## 现状（关键证据）

font_size 15。

## 分步改法

1. 改 theme
2. 抽查 agent HTML

## 不要做什么

不改 parser

## 验收

agent 字与编辑器同量级

## 影响面

rich_document
