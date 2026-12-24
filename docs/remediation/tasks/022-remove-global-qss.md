# Task 022: 移除全局 QSS

**Wave:** W3 | **Issues:** UI-03,14 | **Patterns:** P2

## 目标

11 处 stain 改 objectName scope。

## 必读

- `.cursor/rules/pyside-ui.mdc`
- Skill: `references/ui-tokens.md`

## 涉及文件

`main_window.py`, `reading_app.py`, `llm/studio/theme.py`, 等

## 现状（关键证据）

QWidget {} / * {}。

## 分步改法

1. 清单逐文件 #Root
2. UI-F04 归零

## 不要做什么

只改 scope 不改色

## 验收

侧栏不被染色

## 影响面

shell+EL
