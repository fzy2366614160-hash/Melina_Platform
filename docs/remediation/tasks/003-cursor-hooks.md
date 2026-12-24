# Task 003: 配置 hooks.json

**Wave:** W0 | **Issues:** GUARD-03 | **Patterns:** P13

## 目标

afterFileEdit 触发 check_ui_law --changed-only。

## 必读

- `.cursor/rules/pyside-ui.mdc`
- Skill: `guards/GUARD-SPEC.md`

## 涉及文件

`.cursor/hooks.json`

## 现状（关键证据）

无 hook。

## 分步改法

1. 按 GUARD-SPEC 创建 hooks
2. matcher pyside/**/*.py

## 不要做什么

不要每次全库扫描

## 验收

编辑 pyside 文件后 hook 输出违规

## 影响面

开发流程
