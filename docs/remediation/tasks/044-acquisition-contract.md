# Task 044: 采集契约

**Wave:** W5 | **Issues:** ACQ-01,02,06,10 | **Patterns:** P11,P7

## 目标

FeedSourceSpec/AcquiredItem/registry。

## 必读

- `.cursor/rules/pyside-arch.mdc`
- Skill: `references/acquisition.md`

## 涉及文件

`app/common/acquisition/`, observatory, model.py

## 现状（关键证据）

triple pipeline。

## 分步改法

contracts + mappers + registry

## 不要做什么

不一次迁完 UI

## 验收

单测 mapper；默认源不冲突

## 影响面

acquisition
