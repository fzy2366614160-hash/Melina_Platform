# Task 006: Shell 分帧构建

**Wave:** W1 | **Issues:** STARTUP-01,02,07,08 | **Patterns:** P9

## 目标

_ensure_app_page 分帧或 lazy；复用 workspace payload。

## 必读

- `.cursor/rules/pyside-arch.mdc`
- Skill: `references/async-startup.md`

## 涉及文件

`pyside/app/shell/main_window.py`

## 现状（关键证据）

`main_window.py:1006` 同步构建阻塞事件循环。

## 分步改法

1. 读 async-startup.md
2. 占位 page + QTimer 分帧
3. 避免重复 prefetch

## 不要做什么

不要用 processEvents 代替架构修复

## 验收

首次进文档 spinner 流畅；二次 instant

## 影响面

全部 nav 应用
