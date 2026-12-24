# Task 011: Scratchpad 拖拽条

**Wave:** W1 | **Issues:** DIALOG-01,06 | **Patterns:** P10

## 目标

DragBar 在 QStackedWidget 外；侧栏可拖。

## 必读

- `.cursor/rules/pyside-ui.mdc`
- Skill: `references/dialogs.md`

## 涉及文件

`scratchpad_window.py`

## 现状（关键证据）

drag 在 _right_wrap 内被隐藏。

## 分步改法

1. 外置 _drag_bar
2. side_bar eventFilter
3. 清理死代码

## 不要做什么

不要留唯一 drag 在 stack 内

## 验收

三模式均可拖窗

## 影响面

scratchpad
