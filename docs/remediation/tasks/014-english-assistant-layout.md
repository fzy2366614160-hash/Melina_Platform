# Task 014: 英语助手布局

**Wave:** W1 | **Issues:** DIALOG-03,08 | **Patterns:** P3,P10

## 目标

去三重标题；修 daily_plan 双 head；减 scroll 嵌套。

## 必读

- `.cursor/rules/pyside-ui.mdc`
- Skill: `references/dialogs.md`

## 涉及文件

`english_assistant_panel.py`, `daily_plan_view.py`

## 现状（关键证据）

`daily_plan_view.py:342-343` 重复 head。

## 分步改法

1. 单标题策略
2. 删重复 head
3. 去掉多余 _wrap_scroll

## 不要做什么

不要塞完整 ReadingListeningApp

## 验收

窄窗无三重标题

## 影响面

scratchpad english
