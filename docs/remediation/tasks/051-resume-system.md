# Task 051: 简历维护系统

**Wave:** W6 | **Issues:** —（新功能） | **Patterns:** P1,P5,P9

## 目标

维护三份产物，并由 AI 每周一自动更新：

1. **全维度个人档案** `resume/profile_full.md`：所有经历、项目、技能、成果，不限篇幅，是唯一事实来源。
2. **正式简历** `resume/resume.md`：从全维度档案中挑选、压缩，可直接投递。
3. **PPT 模板若干** `resume/templates/*.pptx`：md + 模板 → 标准简历 PPT。

## 必读

- `shared/personal_store.py`（档案 facets 与 brief，简历更新要读它）
- `shared/day_board.py`、`backend/app/agent/runtime/scene_runtime.py`、`SceneScheduler`（每周触发走 Scene）
- `backend/app/ppt_studio/`（`render_project_to_pptx`）
- `.cursor/skills/platform-iteration/references/remediation-playbook.md`

## 涉及文件

- 新增 `shared/resume_store.py`：数据结构、语义保留校验、版本留档
- 新增 `backend/agent_config/scenes/resume_weekly.json`、`skills/resume_update.md`
- 后端 `/api/resume` GET/PUT、`/api/resume/render` POST（md + template_id → pptx 路径）
- 桌面：个人系统增加「简历」页（或独立 app `resume`），预览 md、对比版本、选模板导出

## 数据

```
data/resume/
  state.json        {last_update_at, last_week_key, versions:[{id,at,file,summary,source}]}
  profile_full.md
  resume.md
  history/<version_id>/{profile_full.md,resume.md}
  templates/<id>.pptx + templates/index.json [{id,name,placeholders}]
```

## 每周更新流程

1. `SceneScheduler` 每天检查一次：今天是周一且 `last_week_key` ≠ 本周 → 触发 Scene `resume_weekly`（错过周一时下次启动补跑）。
2. 收集素材：自 `last_update_at` 以来的 `progress_logs`（仅工作性质）、完成的任务、`work_journal`、个人档案新增条目、长期计划完成的步骤。
3. LLM 第一步只回答「本周是否值得更新」+ 理由（JSON：`{update: bool, reason, additions:[...]}`）。不值得就只写 `last_week_key`，不动文件。
4. 值得更新时，LLM 输出**补丁**而不是全文：`[{section, op: add|merge|rewrite, old_text, new_text, reason}]`。
5. 校验补丁（见下方「语义只增不删」）→ 应用 → 存 history 版本 → 更新 `state.json`。
6. 正式简历从更新后的全维度档案重新生成，同样走校验。

## 语义只增不删（核心约束）

AI 可以在文字层面删、改、加，但**语义上只能增加或合并**，不能让原有的意思消失；只有用户本轮明确要求删改时例外。

实现：

- 把旧文档切成「事实单元」（每个列表项 / 句子一条，带 id）。
- LLM 生成补丁后，再让 LLM 做一次覆盖检查：对每个旧事实单元回答它在新文档中由哪段文字承载（`covered_by`），或 `missing`。
- 有 `missing` 且非用户明确指令 → 拒绝该补丁，保留旧文；在版本记录里写明被拒原因。
- 纯规则兜底：数字、专有名词（公司名、项目名、技术名）在新文档中必须仍出现，否则判 missing。
- 用户在界面或对话中明确说「删掉 X / 改成 Y」时，补丁带 `user_instruction` 字段并记录原话，跳过覆盖检查。

## PPT

- 模板用占位文本 `{{name}}`、`{{summary}}`、`{{experience}}` 等；`templates/index.json` 记录每个模板支持的占位。
- 渲染：把 `resume.md` 按标题切成段，填进占位；超长段落自动拆页。复用 python-pptx，不经过 PPT Studio 的 slide plan。

## 不要做什么

- 不要让 LLM 直接输出整份新简历覆盖旧文件。
- 不要把非工作性质的记录写进正式简历（可进全维度档案）。
- 不要新建第四套定时器，用现有 `SceneScheduler`。

## 验收

- 连续两周模拟数据：第一周有新项目 → 更新并留档；第二周无实质内容 → 不改文件只记周次。
- 构造一个删掉旧项目的补丁 → 被拒绝，版本记录写明原因。
- 用户说「把 XX 公司那段删掉」→ 允许删除，记录原话。
- 选两个模板导出 PPT，内容一致、版式不同。

## 影响面

个人系统、任务数据（只读）、Scene 调度、PPT 渲染。
