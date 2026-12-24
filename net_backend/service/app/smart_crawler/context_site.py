# -*- coding: utf-8 -*-
"""本机资料站：搜索结果是目录页，知识点正文另开，用来决定要不要逐页抓。"""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse


def _page(title: str, body: str) -> bytes:
    html = (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<title>{title}</title></head><body>{body}</body></html>"
    )
    return html.encode("utf-8")


def _index(heading: str, source: str, topics: list[tuple[str, str]]) -> str:
    rows = "".join(
        f"<li><a class='topic' href='{href}'>{name}</a></li>" for name, href in topics
    )
    return (
        f"<main id='index'><h1>{heading}</h1>"
        f"<p id='source'>{source}</p>"
        f"<p id='page-kind'>index</p>"
        f"<ul id='topics'>{rows}</ul></main>"
    )


def _cards(heading: str, source: str, cards: list[tuple[str, str]]) -> str:
    rows = "".join(
        f"<li data-card data-title='{title}'>{body}</li>" for title, body in cards
    )
    return (
        f"<main id='index'><h1>{heading}</h1>"
        f"<p id='source'>{source}</p>"
        "<p id='page-kind'>cards</p>"
        f"<ul id='cards'>{rows}</ul></main>"
    )


class ContextSite:
    def __init__(self) -> None:
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def origin(self) -> str:
        if self._httpd is None:
            return ""
        host, port = self._httpd.server_address[:2]
        return f"http://{host}:{port}"

    def start(self) -> str:
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args) -> None:
                return

            def _send(self, body: bytes, status: int = 200) -> None:
                self.send_response(status)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:  # noqa: N802
                parsed = urlparse(self.path)
                path = parsed.path
                query = (parse_qs(parsed.query).get("q") or [""])[0]
                if path in ("", "/"):
                    body = (
                        "<form id='find' action='/search' method='get'>"
                        "<input id='q' name='q'/>"
                        "<button id='search' type='submit'>搜索</button></form>"
                    )
                    self._send(_page("搜索", body))
                    return
                if path == "/search":
                    self._send(_page("结果", _results(query)))
                    return
                if path == "/index/python-runoob":
                    self._send(_page("菜鸟目录", _index(
                        "Python 教程目录",
                        "https://www.runoob.com/python/python-tutorial.html",
                        [("语法", "/topic/syntax"), ("函数", "/topic/fn"), ("模块", "/topic/mod")],
                    )))
                    return
                if path == "/index/python-docs":
                    self._send(_page("官方目录", _index(
                        "Python 教程目录",
                        "https://docs.python.org/zh-cn/3/tutorial/index.html",
                        [
                            ("输入与输出", "/topic/print"),
                            ("数据结构", "/topic/data"),
                            ("类", "/topic/cls"),
                            ("错误处理", "/topic/err"),
                        ],
                    )))
                    return
                if path == "/index/java":
                    self._send(_page("Java 条目", _cards(
                        "Java 资料",
                        "https://docs.oracle.com/javase/tutorial/",
                        [("啥是 Java 泛型", "把同一段代码用在不同的类型上，编译期仍能检查类型。")],
                    )))
                    return
                if path == "/index/singing":
                    self._send(_page("唱歌目录", _index(
                        "唱歌教程目录",
                        "local://singing",
                        [("呼吸", "/topic/breath"), ("音准", "/topic/pitch"), ("节奏", "/topic/rhythm")],
                    )))
                    return
                if path == "/index/abroad":
                    self._send(_page("留学条目", _cards(
                        "留学方案",
                        "local://study",
                        [
                            ("如何获得留学工签", "毕业后按学校国际处和移民局当季页面申请，先核对专业是否在清单里。"),
                            ("该看的政策入口", "移民局工签说明、学校国际学生办公室。先记链接，不把政策抄成一篇长文。"),
                        ],
                    )))
                    return
                if path == "/topic/print":
                    body = (
                        "<article id='lesson'>"
                        "<h1 data-title>输入与输出</h1>"
                        "<p data-explain>print 把文字送到屏幕，这是后面所有练习的起点。</p>"
                        "<pre data-code>print(&quot;hello&quot;)</pre>"
                        "<p data-exercise>写一个函数，打印两行问候。</p>"
                        "</article>"
                    )
                    self._send(_page("输入与输出", body))
                    return
                if path.startswith("/topic/"):
                    name = path.rsplit("/", 1)[-1]
                    body = (
                        f"<article id='lesson'><h1 data-title>{name}</h1>"
                        "<p data-explain>这一页是完整讲解。目录策略默认不打开它。</p></article>"
                    )
                    self._send(_page(name, body))
                    return
                self._send(_page("没有这一页", "<p>404</p>"), 404)

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        return self.origin

    def stop(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None


def _results(query: str) -> str:
    text = query or ""
    if "python" in text.lower() or "Python" in text:
        hits = [
            ("hit-runoob", "/index/python-runoob", "https://www.runoob.com/python/python-tutorial.html"),
            ("hit-docs", "/index/python-docs", "https://docs.python.org/zh-cn/3/tutorial/index.html"),
        ]
    elif "java" in text.lower() or "Java" in text or "泛型" in text:
        hits = [("hit-java", "/index/java", "https://docs.oracle.com/javase/tutorial/")]
    elif "唱歌" in text:
        hits = [("hit-sing", "/index/singing", "唱歌教程目录")]
    elif "留学" in text or "工签" in text:
        hits = [("hit-abroad", "/index/abroad", "留学与工签条目")]
    else:
        return "<main id='empty'><p>没有对上的资料站。</p></main>"
    rows = "".join(
        f"<li><a id='{hid}' href='{href}'>{label}</a></li>" for hid, href, label in hits
    )
    return f"<main id='results'><ul id='hits'>{rows}</ul></main>"
