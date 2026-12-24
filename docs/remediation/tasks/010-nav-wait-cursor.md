# Task 010: Nav wait_cursor

**Wave:** W1 | **Issues:** STARTUP-02,03 | **Patterns:** P9

## 目标

loading row wait_cursor=True。

## 必读

- `.cursor/rules/pyside-ui.mdc`
- Skill: `references/async-startup.md`

## 涉及文件

`main_window.py`

## 现状（关键证据）

`main_window.py:1050` wait_cursor=False。

## 分步改法

1. 改 start 参数
2. hide 恢复 cursor

## 不要做什么

不能只做 cursor 不做分帧

## 验收

加载时有等待光标

## 影响面

shell
