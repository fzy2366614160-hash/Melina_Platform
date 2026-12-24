# Task 048: HTTP/worker 去重

**Wave:** W5 | **Issues:** ARCH-04,05,06,08,09 | **Patterns:** P5,P8

## 目标

common http client + workers；now_iso 单点。

## 必读

- `.cursor/rules/pyside-arch.mdc`
- Skill: `pyside-arch-law.mdc`

## 涉及文件

work_system_window.py, clients

## 现状（关键证据）

9 clients。

## 分步改法

抽 client；迁 2 apps

## 不要做什么

不要一次改全 app

## 验收

AR-H02 降

## 影响面

platform
