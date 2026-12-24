"""语言知识块：管理者可以写入 Python / Java 篇章，同名小节不覆盖。"""

from __future__ import annotations

import json

from app.agent.config.config_loader import AgentConfigLoader
from app.agent.tools.tool_executor import ToolExecutor
from app.agent.tools.tool_registry import ToolRegistry
from app.code_camp.service import open_code_camp_service
from app.repositories.json_repo import JsonRepository


def _section(title: str, code: str) -> dict:
    explanation = (
        f"{title}要先和已经会的语言对上号，再说它写在文件的哪一行，漏掉或写错时编译或运行会停在哪里。"
        "接着说明为什么后面的小程序离不开它，并让学生看完代码后改一个输入再跑一遍。"
        "不要只给一句定义。把对应关系、放置位置、失败现象和接下来能写的小程序都写进这一段。"
        "学生如果把这一行挪到类外面、漏掉分号或用错类型，报错会指到这一行，所以说明里要写出这个失败长什么样。"
        "看完要能离开示例，自己改一个名字或一个数字，再编译运行一遍。"
    )
    return {"title": title, "explanation": explanation, "code": code}


def _quiz(kind: str, question: str, snippet: str = "") -> dict:
    return {"quiz_type": kind, "question": question, "code_snippet": snippet}


def _iterator_chapter():
    return {
        "language": "python",
        "title": "迭代器",
        "sections": [
            _section("iter", "it = iter([1, 2])"),
            _section("next", "print(next(it))"),
            _section("StopIteration", "try:\n    next(it)\nexcept StopIteration:\n    print('end')"),
            _section("for 如何驱动", "for x in [1, 2]:\n    print(x)"),
            _section("yield", "def gen():\n    yield 1\n    yield 2"),
        ],
        "quizzes": [
            _quiz("output_predict", "iter 之后连续 next 两次，第二次得到什么？", "it = iter([1, 2])\nprint(next(it))\nprint(next(it))"),
            _quiz("debug", "迭代结束后再 next 会怎样？指出异常类型。", "it = iter([])\nnext(it)"),
            _quiz("theory", "for 循环在背后调用的是哪两个方法？"),
            _quiz("fill_code", "把函数改成生成器，逐个交出 1 和 2。", "def gen():\n    pass"),
            _quiz("write", "写一个生成器，依次交出 1 和 2。", "def gen():\n    pass"),
        ],
    }


def test_write_python_iterator_and_skip_duplicate(tmp_path, monkeypatch):
    monkeypatch.setenv("CODE_CAMP_WORKSPACE", str(tmp_path / "workspace.json"))
    service = open_code_camp_service()
    try:
        service.write_chapter(
            language="python",
            title="迭代器",
            sections=[_section("iter", "x")],
            quizzes=[_quiz("theory", "太短")],
        )
    except ValueError:
        pass
    else:
        raise AssertionError("过短的篇章应该被拒绝")
    written = service.write_chapter(**_iterator_chapter())
    assert written["created_chapter"] is True
    assert written["added_sections"] == ["iter", "next", "StopIteration", "for 如何驱动", "yield"]
    assert written["quizzes"] == 5
    again = service.write_chapter(**_iterator_chapter())
    assert again["created_chapter"] is False
    assert again["added_sections"] == []
    assert again["quizzes"] == 0
    outline = service.language_outline("python")
    titles = [c["title"] for c in outline["languages"][0]["chapters"]]
    assert "迭代器" in titles
    java = service.write_chapter(
        language="java",
        title="类",
        sections=[
            _section("类与实例", "class Bag {\n  int n;\n  Bag(int n) { this.n = n; }\n}"),
            _section("构造方法和 this", "Bag bag = new Bag(1);"),
            _section("继承和 super", "class NamedBag extends Bag {\n  NamedBag() { super(0); }\n}"),
        ],
        quizzes=[
            _quiz("theory", "构造方法没有返回类型，它和普通方法差在哪？"),
            _quiz("debug", "漏写 super 时，子类构造能不能编译？", "class NamedBag extends Bag { NamedBag() {} }"),
            _quiz("output_predict", "this.n 指向的是哪一个对象的字段？", "Bag a = new Bag(1);\nBag b = a;"),
            _quiz("fill_code", "补上 equals，使内容相同的 Bag 比较为真。", "public boolean equals(Object o) { return false; }"),
            _quiz("write", "写一个 Bag，构造时记下 n，main 里 new 出来并打印 n。", "public class Bag {\n  public static void main(String[] args) {\n  }\n}"),
        ],
    )
    assert java["language"] == "java"
    java_titles = [c["title"] for c in service.language_outline("java")["languages"][0]["chapters"]]
    assert java_titles == ["类"]


def test_rejects_shallow_or_repeated_lesson(tmp_path, monkeypatch):
    monkeypatch.setenv("CODE_CAMP_WORKSPACE", str(tmp_path / "workspace.json"))
    service = open_code_camp_service()
    same = "public class Hello {\n  public static void main(String[] args) {\n    System.out.println(\"hi\");\n  }\n}"
    try:
        service.write_chapter(
            language="java",
            title="程序怎么跑",
            sections=[_section("文件名", same), _section("main", same), _section("打印", "System.out.println(1);")],
            quizzes=[
                _quiz("write", "写一个程序，打印自己的名字。", "代码骨架"),
                _quiz("debug", "指出类名和文件名不一致的地方。", "public class Hello {}"),
                _quiz("theory", "public class 为什么必须和文件名一样？"),
                _quiz("fill_code", "补上打印。", "System.out.println(___);"),
            ],
        )
    except ValueError as exc:
        assert "同一段代码" in str(exc) or "代码骨架" in str(exc)
    else:
        raise AssertionError("重复示例和空骨架应该被拒绝")


def test_rejects_method_card_and_read_only_quizzes(tmp_path, monkeypatch):
    monkeypatch.setenv("CODE_CAMP_WORKSPACE", str(tmp_path / "workspace.json"))
    service = open_code_camp_service()
    sections = [
        _section("变量与数据类型", "int age = 20;\nString name = \"Alice\";"),
        _section("if-else", "if (age >= 18) {\n  System.out.println(age);\n}"),
        _section("for 循环", "for (int i = 0; i < 3; i++) {\n  System.out.println(i);\n}"),
    ]
    sections[0]["explanation"] = (
        _section("变量", "int age = 20;")["explanation"]
        + "修改原对象：否；返回值：无；抛异常：不正确使用时可能引发编译错误。"
    )
    try:
        service.write_chapter(
            language="java",
            title="Java 基础语法",
            sections=sections,
            quizzes=[
                _quiz("output_predict", "下面这段打印什么？", "int age = 20;\nSystem.out.println(age);"),
                _quiz("theory", "int 用来表示什么？"),
                _quiz("theory", "String 和 int 有什么差别？"),
                _quiz("output_predict", "循环会打印几次？", "for (int i = 0; i < 2; i++) {}"),
            ],
        )
    except ValueError as exc:
        assert "方法卡片" in str(exc) or "fill_code" in str(exc)
    else:
        raise AssertionError("方法卡片和纯看输出的篇章应该被拒绝")


def test_write_two_chapters_in_one_call(tmp_path, monkeypatch):
    monkeypatch.setenv("CODE_CAMP_WORKSPACE", str(tmp_path / "workspace.json"))
    service = open_code_camp_service()
    broken = dict(_iterator_chapter())
    broken["title"] = "半成品"
    broken["quizzes"] = [q for q in broken["quizzes"] if q["quiz_type"] != "write"]
    batch = service.write_chapters(language="java", chapters=[broken])
    assert batch["ok"] is False
    assert "write" in batch["error"]
    one = {
        "title": "程序怎么跑",
        "sections": [
            _section("文件和类", "public class Main {\n  public static void main(String[] args) {\n    System.out.println(\"hi\");\n  }\n}"),
            _section("import", "import java.util.Arrays;\n"),
            _section("编译和运行", "javac Main.java\njava Main"),
        ],
        "quizzes": [
            _quiz("write", "写一个程序，打印 1 到 3。", "public class Main {\n  public static void main(String[] args) {\n  }\n}"),
            _quiz("debug", "文件名和类名不一致时能不能编译？", "public class Hello {}"),
            _quiz("theory", "import 用来做什么？"),
            _quiz("output_predict", "println 会把字打到哪？", "System.out.println(\"hi\");"),
        ],
    }
    two = {
        "title": "语法与方法",
        "sections": [
            _section("类型和变量", "int n = 1;\nString name = \"a\";"),
            _section("if 和 for", "for (int i = 0; i < 3; i++) {\n  if (i > 0) System.out.println(i);\n}"),
            _section("方法", "static int max(int a, int b) {\n  return a > b ? a : b;\n}"),
        ],
        "quizzes": [
            _quiz("write", "写一个方法，返回两个整数里较大的那个，并在 main 里打印。", "public class Main {\n  static int max(int a, int b) {\n    return 0;\n  }\n  public static void main(String[] args) {\n  }\n}"),
            _quiz("fill_code", "补上循环，打印 0 到 2。", "for (int i = 0; i < ___; i++) {}"),
            _quiz("theory", "static 方法不依赖哪一个对象？"),
            _quiz("debug", "指出少了分号的那一行。", "int n = 1\nSystem.out.println(n);"),
        ],
    }
    done = service.write_chapters(language="java", chapters=[one, two])
    assert done["ok"] is True
    assert done["count"] == 2
    titles = [c["title"] for c in service.language_outline("java")["languages"][0]["chapters"]]
    assert titles == ["程序怎么跑", "语法与方法"]


def test_manager_tool_writes_chapter(tmp_path, monkeypatch):
    monkeypatch.setenv("CODE_CAMP_WORKSPACE", str(tmp_path / "workspace.json"))
    reg = ToolRegistry(AgentConfigLoader())
    names = {t["function"]["name"] for t in reg.build_tools_for_groups(["code_camp"], include_load_skill=False)}
    assert "code_camp_write_chapter" in names
    knowledge = JsonRepository(str(tmp_path / "kb.json"), default_data={})
    executor = ToolExecutor(knowledge, knowledge, registry=reg, user_message="给我写 Python 的迭代器")
    raw = executor.execute("code_camp_write_chapter", _iterator_chapter())[0]
    payload = json.loads(raw)
    assert payload["ok"] is True
    assert payload["title"] == "迭代器"
