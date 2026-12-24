# Task 012: EnglishMini 几何持久化

**Wave:** W1 | **Issues:** DIALOG-05 | **Patterns:** P10

## 目标

QSettings 保存 mini window geometry。

## 必读

- `.cursor/rules/pyside-ui.mdc`
- Skill: `references/dialogs.md`

## 涉及文件

`english_mini/mini_window.py`

## 现状（关键证据）

无 persistence。

## 分步改法

1. restore on show
2. debounced save

## 不要做什么

键名不与 scratchpad 冲突

## 验收

重开位置/size 保留

## 影响面

english_mini
