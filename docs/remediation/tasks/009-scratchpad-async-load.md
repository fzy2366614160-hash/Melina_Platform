# Task 009: Scratchpad 异步加载

**Wave:** W1 | **Issues:** STARTUP-06,09 | **Patterns:** P9,P10

## 目标

overlay + 后台 load_scratchpad + 分帧 panel。

## 必读

- `.cursor/rules/pyside-arch.mdc`
- Skill: `references/async-startup.md`

## 涉及文件

`scratchpad_window.py`, `main_window.py`

## 现状（关键证据）

`scratchpad_window.py:769` GUI 线程 HTTP。

## 分步改法

1. 轻 __init__
2. thread load
3. singleShot apply

## 不要做什么

不改 geometry JSON 格式

## 验收

双击文档有进度不冻结

## 影响面

scratchpad
