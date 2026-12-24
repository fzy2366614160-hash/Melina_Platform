# -*- coding: utf-8 -*-
"""本机题库目录站：先搜索该看哪些网页，再进入带折叠内容的站点。"""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse


def _page(title: str, body: str) -> bytes:
    html = (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<title>{title}</title></head><body>{body}</body></html>"
    )
    return html.encode("utf-8")


def _kind_of(query: str) -> str:
    text = (query or "").lower()
    if "口语" in query or "speaking" in text:
        return "speaking"
    if "阅读" in query or "reading" in text:
        return "reading"
    if "听力" in query or "listening" in text:
        return "listening"
    return ""


def _hits(kind: str) -> str:
    bank = {
        "speaking": ("/site/speaking", "结构化口语题库"),
        "reading": ("/site/reading", "结构化阅读材料"),
        "listening": ("/site/listening", "结构化听力材料"),
    }[kind]
    return (
        "<ul id='hits'>"
        f"<li><a id='hit-forum' data-fit='no' data-kind='forum' href='/site/forum?for={kind}'>"
        "闲聊论坛</a><p>只有讨论，没有题目结构。</p></li>"
        f"<li><a id='hit-ad' data-fit='no' data-kind='ad' href='/site/ad?for={kind}'>"
        "资料导航广告</a><p>导流页，没有正文。</p></li>"
        f"<li><a id='hit-bank' data-fit='yes' data-kind='{kind}' href='{bank[0]}'>"
        f"{bank[1]}</a><p>有折叠的结构化条目。</p></li>"
        "</ul>"
    )


def _speaking_body() -> str:
    return (
        "<main id='site'>"
        "<h1>口语题库站</h1>"
        "<p id='summary'>题目默认折起，页面上看不见题干。</p>"
        "<button id='reveal' type='button'>展开隐藏题目</button>"
        "<div id='folded' style='display:none'>"
        "<article data-item data-top='人物类'>"
        "<h2 data-title>一位帮助过你的老师</h2>"
        "<div>"
        "<p data-qtext data-part='part2'>Describe a teacher who helped you learn something difficult.</p>"
        "<ul><li data-hint>who this teacher is</li><li data-hint>what you learned</li></ul>"
        "</div>"
        "</article>"
        "</div>"
        "<script>document.getElementById('reveal').onclick=function(){"
        "document.getElementById('folded').style.display='block';};</script>"
        "</main>"
    )


def _reading_body() -> str:
    return (
        "<main id='site'>"
        "<h1>阅读材料站</h1>"
        "<p id='summary'>正文默认折起。</p>"
        "<button id='reveal' type='button'>展开隐藏正文</button>"
        "<div id='folded' style='display:none'>"
        "<article data-item>"
        "<h2 data-title>清晨的图书馆</h2>"
        "<p data-body>The library opens before the town is busy. "
        "Students leave their bags by the window and read in silence.</p>"
        "</article>"
        "</div>"
        "<script>document.getElementById('reveal').onclick=function(){"
        "document.getElementById('folded').style.display='block';};</script>"
        "</main>"
    )


def _listening_body() -> str:
    return (
        "<main id='site'>"
        "<h1>听力材料站</h1>"
        "<p id='summary'>听写句默认折起。</p>"
        "<button id='reveal' type='button'>展开隐藏听写</button>"
        "<div id='folded' style='display:none'>"
        "<article data-item>"
        "<h2 data-title>车站广播</h2>"
        "<p data-line>The next train leaves from platform three.</p>"
        "<p data-line>Please stand behind the yellow line.</p>"
        "</article>"
        "</div>"
        "<script>document.getElementById('reveal').onclick=function(){"
        "document.getElementById('folded').style.display='block';};</script>"
        "</main>"
    )


class CatalogSite:
    """只在 127.0.0.1 上提供搜索页和三个演示站。"""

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

            def _send(self, status: int, body: bytes) -> None:
                self.send_response(status)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:  # noqa: N802
                parsed = urlparse(self.path)
                path = parsed.path
                query = parse_qs(parsed.query)
                if path in ("", "/"):
                    body = (
                        "<main id='start'>"
                        "<h1>还没有指定网站</h1>"
                        "<p>如果不知道该打开哪一页，先搜索该看哪些网页。</p>"
                        "<form id='find' action='/search' method='get'>"
                        "<input id='q' name='q' placeholder='例如：托福 阅读材料'/>"
                        "<button id='search' type='submit'>搜索该看哪些网页</button>"
                        "</form></main>"
                    )
                    self._send(200, _page("先搜索", body))
                    return
                if path == "/search":
                    q = (query.get("q") or [""])[0]
                    kind = _kind_of(q)
                    if not kind:
                        body = (
                            "<main id='need-query'>"
                            "<h1>查询还没指明材料类型</h1>"
                            "<p>先确定要搜哪一类网页。</p>"
                            "<a id='pick-speaking' href='/search?q=" + quote("口语题库") + "'>口语题库该搜哪些站</a>"
                            "<a id='pick-reading' href='/search?q=" + quote("阅读材料") + "'>阅读材料该搜哪些站</a>"
                            "<a id='pick-listening' href='/search?q=" + quote("听力材料") + "'>听力材料该搜哪些站</a>"
                            "</main>"
                        )
                        self._send(200, _page("先缩小搜索", body))
                        return
                    body = (
                        f"<main id='results'><h1>搜索：{q}</h1><p>候选网页如下，先看结构再决定进哪一个。</p>"
                        + _hits(kind) + "</main>"
                    )
                    self._send(200, _page("搜索结果", body))
                    return
                if path == "/site/forum":
                    self._send(200, _page("论坛", "<main id='empty'><p>今天天气不错。没有题目。</p></main>"))
                    return
                if path == "/site/ad":
                    self._send(200, _page("广告", "<main id='empty'><p>点击下载资料包。没有正文。</p></main>"))
                    return
                if path == "/site/speaking":
                    self._send(200, _page("口语题库", _speaking_body()))
                    return
                if path == "/site/reading":
                    self._send(200, _page("阅读材料", _reading_body()))
                    return
                if path == "/site/listening":
                    self._send(200, _page("听力材料", _listening_body()))
                    return
                self._send(404, _page("没有这一页", "<p>404</p>"))

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        return self.origin

    def stop(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
