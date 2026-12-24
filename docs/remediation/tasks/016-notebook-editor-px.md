# Task 016: Notebook px 字号

**Wave:** W2 | **Issues:** EDITOR-01,06,10 | **Patterns:** P2

## 目标

spin 改 px；默认 FONT_BODY；pull pixelSize。

## 必读

- `.cursor/rules/pyside-ui.mdc`
- Skill: `references/rich-text.md`

## 涉及文件

`notebook_app_window.py`

## 现状（关键证据）

spin 17pt vs widget 18px。

## 分步改法

1. spin 16-26 px
2. pull pixelSize

## 不要做什么

不改 storage

## 验收

spin 与正文一致

## 影响面

notebook
