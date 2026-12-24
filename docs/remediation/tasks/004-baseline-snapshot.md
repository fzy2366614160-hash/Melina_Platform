# Task 004: baseline 快照

**Wave:** W0 | **Issues:** GUARD-04 | **Patterns:** P13

## 目标

task 002 后运行 --update-baseline。

## 必读

- `.cursor/rules/pyside-ui.mdc`
- Skill: `guards/GUARD-SPEC.md`

## 涉及文件

`docs/remediation/guards/baseline.json`

## 现状（关键证据）

baseline 为空占位。

## 分步改法

1. 全库 scan
2. 写入 per-file 计数

## 不要做什么

不要手改降低计数

## 验收

baseline 有条目；棘轮生效

## 影响面

guard
