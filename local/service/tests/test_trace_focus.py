import json

from app.agent import shared_modules
from app.code_camp.agent_tools import run_code_camp_tool


def test_tool_step_hides_article_body():
    focus = shared_modules.load("trace_focus")
    lines = focus.tool_step_lines(
        "code_camp_write_chapter",
        {"language": "java", "title": "容器", "sections": [{"code": "class Huge {}"}]},
        '{"ok": true}',
    )
    assert lines == ["调用 code_camp_write_chapter：java · 容器", "结果：已写入"]
    assert "Huge" not in " ".join(lines)


def test_old_trace_keeps_tool_name_only():
    focus = shared_modules.load("trace_focus")
    shown = focus.present_trace_step(
        '步骤 2 — 调用「mcp_kb_create_article」 参数={"title": "Java 容器", "content": "# 很长的课文"}'
    )
    assert shown.startswith("调用 mcp_kb_create_article")
    assert "很长" not in shown


def test_empty_payload_does_not_drop_cached_rows():
    keep = shared_modules.load("llm_stream").keep_rows
    previous = [{"path": "a.py", "title": "两数之和"}, {"path": "b.py", "title": "有效的括号"}]
    assert keep(previous, [], "path") == previous
    assert keep(previous, [{"path": "b.py", "title": "有效的括号"}], "path")[0]["path"] == "a.py"


def test_stream_events_emit_text_then_tool():
    class _Fn:
        def __init__(self, name="", arguments=""):
            self.name = name
            self.arguments = arguments

    class _Call:
        def __init__(self, index, name="", arguments="", call_id=""):
            self.index = index
            self.id = call_id
            self.function = _Fn(name, arguments)

    class _Delta:
        def __init__(self, content="", calls=None):
            self.content = content
            self.tool_calls = calls

    class _Chunk:
        def __init__(self, delta):
            self.choices = [type("C", (), {"delta": delta})()]
            self.usage = None

    events = list(
        shared_modules.load("llm_stream").iter_stream_events(
            [
                _Chunk(_Delta("先看目录")),
                _Chunk(_Delta("", [_Call(0, "code_camp_list_language", "{}", "c1")])),
            ]
        )
    )
    assert events[0] == ("text", "先看目录")
    assert events[1] == ("tool", "code_camp_list_language")
    assert events[-1][0] == "done"


def test_unknown_code_camp_tool():
    data = json.loads(run_code_camp_tool("nope", {}))
    assert data["ok"] is False
