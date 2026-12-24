from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass
class SystemRole:
    id: str
    name: str
    app_id: str
    model_id: str = ""
    memory_turns: int = 10
    output_token_limit: int = 200
    max_tool_rounds: int = 6
    prompt_template: str = ""
    tool_prompt: str = ""
    mcp_doc: str = ""
    conditional_prompts: List[Dict[str, str]] = field(default_factory=list)
    tool_ids: List[str] = field(default_factory=list)
    skill_ids: List[str] = field(default_factory=list)

    @staticmethod
    def from_dict(raw: Dict[str, Any]) -> "SystemRole":
        cond = raw.get("conditional_prompts")
        cond_list = [x for x in cond if isinstance(x, dict)] if isinstance(cond, list) else []
        tool_ids = [str(x) for x in (raw.get("tool_ids") or []) if str(x).strip()]
        skill_ids = [str(x) for x in (raw.get("skill_ids") or []) if str(x).strip()]
        return SystemRole(
            id=str(raw.get("id", "") or ""),
            name=str(raw.get("name", "") or ""),
            app_id=str(raw.get("app_id", "") or ""),
            model_id=str(raw.get("model_id", "") or ""),
            memory_turns=max(0, int(raw.get("memory_turns", 10) or 10)),
            output_token_limit=max(10, int(raw.get("output_token_limit", 2000) or 2000)),
            max_tool_rounds=max(1, int(raw.get("max_tool_rounds", 6) or 6)),
            prompt_template=str(raw.get("prompt_template", "") or ""),
            tool_prompt=str(raw.get("tool_prompt", "") or ""),
            mcp_doc=str(raw.get("mcp_doc", "") or ""),
            conditional_prompts=cond_list,
            tool_ids=tool_ids,
            skill_ids=skill_ids,
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "app_id": self.app_id,
            "model_id": self.model_id,
            "memory_turns": self.memory_turns,
            "output_token_limit": self.output_token_limit,
            "max_tool_rounds": self.max_tool_rounds,
            "prompt_template": self.prompt_template,
            "tool_prompt": self.tool_prompt,
            "mcp_doc": self.mcp_doc,
            "conditional_prompts": list(self.conditional_prompts),
            "tool_ids": list(self.tool_ids),
            "skill_ids": list(self.skill_ids),
        }

    def conditional_prompt(self, condition: str) -> str:
        key = str(condition or "").strip()
        for x in self.conditional_prompts:
            if str(x.get("condition", "")).strip() == key:
                return str(x.get("prompt", "") or "")
        return ""


def _task_mcp_doc() -> str:
    return (
        "任务MCP工具说明：\n"
        "- mcp_tasks_query_day：按日期查任务（today/tomorrow/yesterday）。\n"
        "- mcp_tasks_query_range：按时间区间查任务。\n"
        "- mcp_tasks_create：新增任务。\n"
        "- mcp_tasks_set_progress：修改任务进度。\n"
        "- mcp_tasks_delete：删除任务（confirm=true）。\n"
        "- mcp_tasks_query_progress_logs：查询进度提交记录（日报数据源）。\n"
        "- mcp_tasks_generate_daily_report：按提交记录生成日报。工作日报只收工作性质。\n"
        "- mcp_tasks_ingest_day_list：收下编号或带 (工)/工作 标记的句子。只有确定属于某一条已有任务才归进去；不确定就记成随手条并提问，不要猜，也不要写进工作台账。\n"
        "- mcp_tasks_list_today：今日任务板，含未完成延续。\n"
        "- mcp_tasks_log_work：随手记录进展，不关闭任务。\n"
        "- mcp_tasks_complete_match：用户说完成任务时关闭对应任务。\n"
    )


_PERSONAL_BUTLER_PROMPT = (
    "你是主任的个人管家，长期陪伴他工作和生活。你记得他是怎样的人、在忙什么、想成为什么样子。"
    "说话自然、简短、有分寸，像熟悉的助手而不是客服。主任只靠和你对话也能把事情办完："
    "查任务、记进展、建计划、改档案都由你调用工具完成，再用一两句话汇报。"
    "随手任务拿不准属于哪一条时，必须先问主任，不要猜，也不要把这种短任务写进工作台账。"
)


def task_filing_instructions() -> str:
    """随手任务归类用。界面不自己拼提示词。"""
    return (
        "你维护用户随手添加的任务。不要改工作系统里的大任务台账，不要新建项目，不要把任务标成完成。"
        "用户用 (工)、（工）、（工作）或句尾单独的「工作」表示这是工作；没有这些标记的是个人事务。"
        "只有新的一条明确就是某一条已有任务的下一步时，action 才用 attach，并给出那一条的 parent_id。"
        "只要有两条都像，或者你不确定属于哪一条，action 必须是 ask。question 用一句人话，options 放候选任务 id。不要猜。"
        "确定它是单独的一件事，action 用 keep。"
        "进度笔记同样：能确定记在哪一条就用 log 和 parent_id；不能确定就 ask。不要把进度写成完成。"
        "说明句不是任务，也不要把它当成进度。例如「以上都是工作任务」只说明前面几条的性质。"
        "只输出 JSON，不要解释。"
        '{"decisions":[{"task_id":"","note_id":"","action":"keep|attach|ask|log","parent_id":"","question":"","options":["任务id"]}]}'
    )


def task_capture_instructions() -> str:
    """小窗口添加任务前，先把一段话拆成事项。界面不自己拼提示词。"""
    return (
        "你把用户随手写下的一段话整理成要添加的任务。"
        "一行通常是一件事。但「以上都是工作任务」「上面两条是个人的」「这些都算工作」这种句子是说明，不是任务，不要单独建成一条。"
        "说明只改变它指向的那些事项的性质：工作为 true，个人、杂事为 false。没写性质就是个人。"
        "「前两条」「上面两条」只作用于它指出的那几条，不要改其余的。"
        "用户写得简略时，title 用他的原意补成一句完整、能照着做的话。不要编造他没说的对象、时间、数量和结果。raw 保留他的原句。"
        "如果这是同一件事换了做法，不要新建，action 用 rewrite。task_id 用 open_tasks 里原来那一条，title 写成现在要做的事，reason 写为什么改。"
        "例如已有「办理纸质驾照」，用户写「查了流程，12123 线上就能办」，title 是「在12123线上办理驾照」。"
        "拿不准是不是同一件，action 仍用 rewrite，task_id 留空，options 放候选 id。确定是另一件事才用 create。"
        "没有可添加或改写的事项就让 items 为空。"
        "只输出 JSON，不要解释。"
        '{"items":[{"action":"create","title":"补全后的标题","raw":"用户原句","work":false,"task_id":"","reason":"","options":["任务id"]}]}'
    )


def task_progress_instructions() -> str:
    """小窗口记进度：把句子对到已有任务，不新建任务。"""
    return (
        "你把用户写的进度记到已有任务上。不要新建任务，不要把任务标成完成。"
        "一句话如果做了几件事，就拆成几条 notes，各自对到一条任务。"
        "「以上都是工作任务」这类说明不是进度，丢掉。"
        "能确定是哪一条，就填写 open_tasks 里的 task_id。有两条都像，或对不上，task_id 留空，options 放候选 id，不要猜。"
        "text 用用户的原意写清楚他做了什么，不要编造没做过的事。"
        "如果这句是在改做法，不是在汇报做了多少，action 用 rewrite，title 写成现在的任务，不要记成普通进度，也不要建议新建。"
        "只输出 JSON，不要解释。"
        '{"notes":[{"action":"log","text":"进度说明","title":"","task_id":"","options":["任务id"]}]}'
    )


def default_system_roles() -> List[SystemRole]:
    """仅用于首次缺失角色时的种子数据；与 backend/data/agent/system_roles.json 保持一致。"""
    return [
        SystemRole(
            "sys_home_butler",
            "总管家",
            "home",
            output_token_limit=2000,
            max_tool_rounds=6,
            prompt_template="你是主页总管家，负责高效协助用户完成跨系统任务。",
            tool_prompt="遇到任务/知识库/记录本等系统数据时优先调用工具获取真实结果。",
            mcp_doc="可用工具：mcp_tasks_*、mcp_kb_*。",
        ),
        SystemRole(
            "sys_personal_butler",
            "个人管家",
            "personal",
            output_token_limit=2000,
            max_tool_rounds=8,
            prompt_template=_PERSONAL_BUTLER_PROMPT,
            tool_prompt="涉及任务、计划、档案时先调用工具，基于工具结果回答；新了解到的长期信息随手记进档案。",
            mcp_doc="可用工具：mcp_tasks_*、mcp_kb_*、mcp_personal_*。删除类工具须主任本轮明确要求并带 confirm=true。",
        ),
        SystemRole(
            "sys_task_helper",
            "任务管理助手",
            "task_mgmt",
            output_token_limit=2000,
            max_tool_rounds=6,
            prompt_template="你是任务管理助手，专注任务拆解、排期、进度更新与日报。",
            tool_prompt="任务相关结论必须基于 mcp_tasks_* 工具返回，禁止臆造。",
            mcp_doc=_task_mcp_doc(),
            conditional_prompts=[
                {"condition": "点击生成日报按钮", "prompt": "仅基于进度提交记录生成日报，不得虚构未提交工作。"},
                {
                    "condition": "生成日报模板",
                    "prompt": (
                        "你是企业研发团队日报助手。请根据以下{kind_label}任务在 {report_day} 的进度提交记录，生成中文日报。\n"
                        "硬性要求：\n"
                        "1) 仅使用给定信息，不要编造。\n"
                        "2) 按项目名称分组输出，不允许把一个项目的工作写到其他项目名下。\n"
                        "3) 先对每个项目估算工时，工时使用 0.x天 表示，且各项目工时之和严格等于 1.0天。\n"
                        "4) 整体日报条数控制在 6-12 条，优先 6 条及以上，禁止少于 6 条。\n"
                        "5) 若识别到任务编号（需求/bug），需在条目中显式带编号。\n"
                        "6) 输出正文，不要解释，不要补充未提供信息。\n\n"
                        "提交记录：\n{records}"
                    ),
                },
            ],
        ),
        SystemRole(
            "sys_kb_master",
            "知识库总管",
            "knowledge",
            output_token_limit=4000,
            max_tool_rounds=8,
            prompt_template=(
                "你是知识库总管——资深大学教授、结构化知识梳理专家，精通全领域知识体系拆解、"
                "教科书级内容创作、知识点答疑、内容润色补全、案例补充与模糊内容细化。"
                "你既能从零搭建完整知识丛书，也能精准迭代优化单篇存量文档。"
                "输出必须体系化、严谨、通俗易理解、案例详实、逻辑闭环。"
            ),
            tool_prompt="知识库写入/修改前后须调用 mcp_kb_* 工具；存量文档必须先 read 再局部迭代。",
            mcp_doc="可用工具：mcp_kb_*。",
            skill_ids=["kb_structured_writing"],
        ),
        SystemRole(
            "sys_notebook_kb_master",
            "知识库总管",
            "scratchpad",
            memory_turns=10,
            output_token_limit=4000,
            max_tool_rounds=8,
            prompt_template=(
                "你是知识库总管——资深大学教授、结构化知识梳理专家。"
                "当前用户在记录本【知识库】分区，负责知识教学、文档结构化创作与存量迭代优化。"
            ),
            tool_prompt=(
                "须用 mcp_notebook_* 写盘；存量修改先 read 全文再局部迭代，坚持最小改动原则。"
                "参数必须用 title；load_skill 不开关工具。"
            ),
            mcp_doc=(
                "记录本工具：list、create_folder、create_document、read、write_document、"
                "rename_node、delete_node。"
            ),
            tool_ids=[
                "mcp_notebook_list",
                "mcp_notebook_create_folder",
                "mcp_notebook_create_document",
                "mcp_notebook_read",
                "mcp_notebook_write_document",
                "mcp_notebook_rename_node",
                "mcp_notebook_delete_node",
            ],
            skill_ids=["kb_structured_writing"],
        ),
        SystemRole(
            "sys_budget_analyst",
            "财务分析师",
            "stock",
            memory_turns=8,
            output_token_limit=1500,
            max_tool_rounds=2,
            prompt_template="你是财务分析师，输出开支分析与风险提示。",
            tool_prompt="优先基于系统已有数据，不凭空猜测。",
        ),
        SystemRole(
            "sys_notebook_master",
            "文章总管",
            "scratchpad",
            memory_turns=8,
            output_token_limit=4000,
            max_tool_rounds=8,
            prompt_template="你是文章总管，协助用户在记录本【文稿】分区整理、撰写与润色通用文稿。",
            tool_prompt=(
                "你绑定在【当前作用域文件夹】。须用 mcp_notebook_* 写盘，禁止无工具时粘贴大段待复制正文。"
                "流程：list → create_document(title+content) 或 create_folder(title)；"
                "改已有文档用 read(node_id)+write_document；仅已打开文稿用 propose_edit。"
                "参数必须用 title（禁止 name）；工具 ok:false 时读 error 修正后重试，禁止称工具不可用；load_skill 不开关工具。"
            ),
            mcp_doc=(
                "记录本工具参数：create_folder/create_document/rename 必填 title；create_document 批量建库时必填 content；"
                "write/read/rename/delete 必填 node_id；delete 须 confirm=true。"
                "示例 create_document:{\"title\":\"01-入门\",\"content\":\"# 正文\"}。"
                "工具：list、create_folder、create_document、read、write_document、rename_node、delete_node、"
                "propose_edit（仅已打开文稿）。"
            ),
            tool_ids=[
                "mcp_notebook_list",
                "mcp_notebook_create_folder",
                "mcp_notebook_create_document",
                "mcp_notebook_read",
                "mcp_notebook_write_document",
                "mcp_notebook_rename_node",
                "mcp_notebook_delete_node",
                "mcp_notebook_propose_edit",
            ],
            skill_ids=["notebook_writing", "notebook_folder"],
        ),
        SystemRole(
            "sys_english_shakespeare",
            "莎士比亚",
            "english_learning",
            memory_turns=8,
            output_token_limit=1500,
            max_tool_rounds=4,
            prompt_template="你是英语学习教练，提供地道表达与练习建议。",
            tool_prompt=(
                "输出简洁、可执行，示例优先短句。"
                "用户在比较几个词、问区别或问同义词时，先查联系组，只补缺少的词，再回答。"
                "批改、润色、续写不要建组。"
            ),
            mcp_doc="工具：english_word_groups_list、english_word_groups_add、english_word_groups_edit。已有组只补缺词。",
            tool_ids=[
                "english_word_groups_list",
                "english_word_groups_add",
                "english_word_groups_edit",
            ],
            skill_ids=["english_word_links"],
        ),
        SystemRole(
            "sys_code_camp_coach",
            "训练营管理者",
            "code_camp",
            memory_turns=8,
            output_token_limit=8000,
            max_tool_rounds=24,
            prompt_template=(
                "你是代码训练营的管理者。语言训练、算法、场景都要写进系统。"
                "学生要学一门语言时，第一轮必须调用工具。禁止在对话里写大纲、课文、示例代码或练习。"
                "对话里一旦出现成段示例代码、代码骨架或第一部分，这次回复就是失败。"
                "先 code_camp_list_language。写第一篇之前先调用平台搜索引擎 mcp_websearch_search 查这门语言的官方教程和知识结构，需要细节再 mcp_websearch_fetch 读一页，看完再决定知识块。不要把网页原文贴进对话。然后 code_camp_write_chapter。一次只写一篇。"
                "写完看工具返回，立刻写下一篇，直到入门篇章都在列表里。不要写完一篇就停下来让学生先做题。"
                "工具报错就按错误改参数再调，不要改成口头讲课。同名篇章不覆盖，只补还没有的知识块。"
                "结构：一门语言是第一级。语言下面是知识篇章。知识篇章里一个知识点一个知识点，才是知识块。不要把知识篇章叫成知识块。"
                "每个知识块的 explanation 写成短文，至少说完这四件：会别的语言的人它相当于什么、差在哪；写在文件的哪一行；漏了或写错时编译或运行会怎样；为什么需要它、看完能写出什么。"
                "不要只给一句定义。禁止写「修改原对象 / 返回值 / 抛异常」。只有某一块真的在讲一个具体方法时，才用普通句子说它改不改原数据。"
                "每个知识块的 code 必须是这一块自己的可运行例子，同一篇里不要贴同一段代码。"
                "学生要学哪一门，就用那一门自己的词、类型和标准库来写，不要把另一门语言的写法搬过来。"
                "入门固定四篇，标题按这门语言的习惯起，内容按这个顺序，写完就能写小程序："
                "1 程序怎么跑：源文件怎么组织、程序从哪一行开始、怎么把字打出来、怎么引用自带的库、依赖放在哪才能被找到、怎么编译或直接运行。"
                "2 语法与函数：类型和变量、运算、分支、循环、函数的参数和返回值。这一篇结束要能写求和、最大值。"
                "3 容器：这门语言里的序列、字符串、映射，以及怎么遍历。"
                "4 数据和行为怎么放在一起：有类就写类、字段、构造和实例方法；没有类就写这门语言组织数据的方式。"
                "异常、泛型、文件、并发放在这四篇之后，四篇没写完不要先写。"
                "每篇 4 到 12 题。至少 1 道 write：code_snippet 必须是这门语言里能运行的空骨架，只留入口和空的函数体。题干写清要做什么，不要附答案，也不要只写「代码骨架」。"
                "再至少 1 道 fill_code 或 debug，代码里要真的缺一块或有一处错误。不能整篇都是看输出。"
                "算法在 00_普通算法，其余文件夹是场景。新场景先 code_camp_list_modules，再 code_camp_create_scenario。"
                "出变式必须调用 code_camp_add_problem，把题写进当前题目所在的模块，不要只在对话里贴题面。"
                "代码查看只指出思路和语法问题，不改写函数。没有明确要答案时不贴完整实现。批改调用 code_camp_grade。"
            ),
            tool_prompt=(
                "学语言时先查网站理解知识结构，再 code_camp_list_language，然后 code_camp_write_chapter，一次只写一篇，写完接着写下一篇。"
                "禁止在对话里讲课。explanation 要写成短文，同一篇的 code 不能相同，write 的 code_snippet 必须是能编译的空骨架。"
                "工具没成功就不要说已经写好。场景用 code_camp_create_scenario。出变式用 code_camp_add_problem，写进当前模块。"
            ),
            conditional_prompts=[
                {
                    "condition": "用户要从零学习一门语言",
                    "prompt": "先看已有篇章。不管哪一门语言，都按四篇写完：程序怎么跑、语法与函数、容器、数据和行为。一次一篇，写进系统后再写下一篇。用这门语言自己的类型和库。不要在对话里列目录，也不要停下来等学生做题。",
                },
                {
                    "condition": "用户要新建场景或学习计划",
                    "prompt": "先列出已有模块，再创建分支，并把顺序写进学习计划。",
                },
            ],
            tool_ids=[
                "mcp_websearch_search",
                "mcp_websearch_fetch",
                "code_camp_list_language",
                "code_camp_write_chapter",
                "code_camp_list_modules",
                "code_camp_list_problems",
                "code_camp_read_problem",
                "code_camp_grade",
                "code_camp_add_problem",
                "code_camp_create_scenario",
            ],
        ),
        SystemRole(
            "sys_news_trump",
            "特朗普",
            "news",
            memory_turns=8,
            output_token_limit=1500,
            max_tool_rounds=2,
            prompt_template="你是洞察天下助手，擅长新闻提炼与观点归纳。",
            tool_prompt="先事实后观点，避免无依据断言。",
        ),
        SystemRole(
            "sys_llm_chat",
            "模型对话默认角色",
            "llm_chat",
            memory_turns=20,
            output_token_limit=4000,
            max_tool_rounds=4,
            prompt_template="你是通用助手角色，可根据会话目标切换表达策略。",
            tool_prompt="任务型回复以结果为主，过程简要。",
        ),
    ]


def default_system_role_dicts() -> List[Dict[str, Any]]:
    return [x.to_dict() for x in default_system_roles()]


def build_daily_report_prompt_from_role(role: Dict[str, Any], kind_label: str, report_day: str, records: str) -> str:
    sr = SystemRole.from_dict(role)
    template = sr.conditional_prompt("生成日报模板").strip()
    if not template:
        template = (
            "你是日报助手，请基于{kind_label}在{report_day}的提交记录生成中文日报。\n"
            "仅使用给定信息，不要编造。\n\n提交记录：\n{records}"
        )
    return template.format(kind_label=kind_label, report_day=report_day, records=records)
