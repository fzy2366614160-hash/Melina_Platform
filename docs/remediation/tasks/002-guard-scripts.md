# Task 002: 实现 guard 脚本

**Wave:** W0 | **Issues:** GUARD-02 | **Patterns:** P13

## 目标

实现 check_ui_law.py / check_arch_law.py（见 GUARD-SPEC.md）。

## 必读

- `.cursor/rules/pyside-ui.mdc`
- Skill: `guards/GUARD-SPEC.md`

## 涉及文件

`scripts/check_ui_law.py`, `scripts/check_arch_law.py`, `docs/remediation/guards/fixtures/`

## 现状（关键证据）

脚本尚未实现。

## 分步改法

1. 读 GUARD-SPEC 规则表
2. 实现 UI-F01..F07, AR-H01..H05
3. fixtures + smoke test

## 不要做什么

不要无 baseline 时要求全库 0 违规

## 验收

1. bad fixtures exit 1
2. `--changed-only` 可用

## 影响面

所有 PySide 改动
