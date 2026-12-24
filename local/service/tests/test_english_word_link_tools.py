"""英语助手的联系组工具：已有组只补缺词，对话轮次会把工具结果写进 workspace。"""

from __future__ import annotations

from app.agent import shared_modules
from app.agent.config.config_loader import AgentConfigLoader
from app.agent.skills.skill_registry import SkillRegistry
from app.agent.tools.english_word_links import complete_with_tools
from app.agent.tools.tool_registry import ToolRegistry


class _Fn:
    def __init__(self, name, arguments):
        self.name = name
        self.arguments = arguments


class _Call:
    def __init__(self, name, arguments):
        self.id = "call-1"
        self.function = _Fn(name, arguments)


class _Msg:
    def __init__(self, content="", calls=None):
        self.content = content
        self.tool_calls = calls or []


class _Resp:
    def __init__(self, message):
        self.choices = [type("C", (), {"message": message})()]
        self.usage = None


def test_english_app_exposes_the_word_link_tools_and_skill():
    registry = ToolRegistry()
    names = {item["function"]["name"] for item in registry.build_tools_for_groups(["english"], include_load_skill=False)}
    assert names == {
        "english_word_groups_list",
        "english_word_groups_add",
        "english_word_groups_edit",
    }
    skill = AgentConfigLoader().get_skill("english_word_links")
    assert skill is not None
    assert "english_learning" in skill.apps
    matched = SkillRegistry().match_triggers(
        "english_learning",
        "section 和 division 作为部门的时候有什么区别",
        names,
    )
    assert "english_word_links" in matched


def test_tool_round_adds_only_the_missing_word():
    links = shared_modules.load("word_links")
    ws = {"word_link_groups": [], "word_link_members": [], "words": [{"lemma": "section", "favorited": True}]}
    links.add_lemmas(ws, ["section", "department"], summary="部门", notes=[{"lemma": "section", "note": "小部门"}])
    seen = {"n": 0}

    def chat(messages, tools):
        seen["n"] += 1
        if seen["n"] == 1:
            assert tools
            return _Resp(_Msg(calls=[_Call(
                "english_word_groups_add",
                '{"lemmas":["section","department","division"],"notes":[{"lemma":"division","note":"划分出来的一块"}]}',
            )]))
        joined = " ".join(str(item.get("content") or "") for item in messages)
        assert "division" in joined
        return _Resp(_Msg("division 是划分出来的一块。"))

    text, changed, _usage = complete_with_tools(
        [{"role": "user", "content": "division 和它们有什么区别"}],
        chat,
        ws,
    )
    assert changed is True
    assert "division" in text
    lemmas = {item["lemma"].lower() for item in links.all_groups(ws)[0]["members"]}
    assert lemmas == {"section", "department", "division"}
    assert ws["words"][0]["favorited"] is True
