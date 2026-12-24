# Task 008: 延迟 torch 导入

**Wave:** W1 | **Issues:** STARTUP-05 | **Patterns:** P9

## 目标

SpeakingApp import 推迟到口语 tab。

## 必读

- `.cursor/rules/pyside-arch.mdc`
- Skill: `references/async-startup.md`

## 涉及文件

`english_learning_window.py`, `speaking_app.py`

## 现状（关键证据）

`tts_engine_for_speaking.py:37` import torch。

## 分步改法

1. lazy import SpeakingApp
2. 验证 oral 前无 torch

## 不要做什么

不要删 Speaker 单例

## 验收

进英语不 load torch；口语 TTS 可用

## 影响面

english_learning
