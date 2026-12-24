# Task 005: typography 遗留别名

**Wave:** W0 | **Issues:** GUARD-05 | **Patterns:** P2

## 目标

文档化 FONT_XXL 等 Deprecated；guard 报 40px。

## 必读

- `.cursor/rules/pyside-ui.mdc`
- Skill: `references/ui-tokens.md`

## 涉及文件

`pyside/app/common/typography.py`

## 现状（关键证据）

FONT_XXL=40 仍导出。

## 分步改法

1. docstring 仅 16-26 为新代码
2. UI-F06 覆盖 legacy px

## 不要做什么

不要本任务 mass-replace 694 处

## 验收

typography 注释清晰；guard 报 40px

## 影响面

字号迁移前置
