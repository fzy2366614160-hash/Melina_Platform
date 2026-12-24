# Task 007: 英语 Tab 懒加载

**Wave:** W1 | **Issues:** STARTUP-04 | **Patterns:** P9

## 目标

tab 首次选中再 build；推迟 _refresh_all。

## 必读

- `.cursor/rules/pyside-arch.mdc`
- Skill: `references/async-startup.md`

## 涉及文件

`english_learning_window.py`

## 现状（关键证据）

`english_learning_window.py:197-216` 一次建 11 tab。

## 分步改法

1. _built_tabs
2. tabChanged 构建
3. home 可先部分 refresh

## 不要做什么

不要破坏 navigate_to(home)

## 验收

首次进英语 home 快速可点

## 影响面

english_learning
