# Task 040: TTS/ASR 降级

**Wave:** W4 | **Issues:** ENG-08,09,16 | **Patterns:** P1,P5,P8

## 目标

缺失 Component 友好提示；路径统一。

## 必读

- `.cursor/rules/pyside-arch.mdc`
- Skill: `—`

## 涉及文件

`common/tts`, `common/asr`, `block_flow.py`

## 现状（关键证据）

English_Component missing。

## 分步改法

状态说明；abs path helper

## 不要做什么

无 silent fail

## 验收

回放/ASR 可预期

## 影响面

english audio
