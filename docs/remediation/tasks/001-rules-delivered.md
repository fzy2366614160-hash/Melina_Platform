# Task 001: Cursor rules 已交付

**Wave:** W0 | **Issues:** GUARD-01 | **Patterns:** P13

## 目标

确认 .cursor/rules 两文件存在且 alwaysApply；后续任务引用。

## 必读

- `.cursor/rules/pyside-ui.mdc`
- Skill: `platform-iteration/SKILL.md`

## 涉及文件

`.cursor/rules/pyside-ui-law.mdc`, `pyside-arch-law.mdc`

## 现状（关键证据）

审计已创建 rules；无 .cursor/rules 时 skill 不会被强制注入。

## 分步改法

1. 验证 frontmatter globs/alwaysApply
2. 在 PR/任务描述 @ rules

## 不要做什么

不要创建第二套冲突 rules

## 验收

1. 两 mdc 存在
2. 内容含字号 16-26 与 drag 规则

## 影响面

全平台
