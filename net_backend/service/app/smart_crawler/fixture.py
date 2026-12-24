# -*- coding: utf-8 -*-
"""本机演示站：广告遮罩、登录、验证码图、主页、两条下载策略。"""

from __future__ import annotations

import random
import string
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_CLIP = b"SMARTCRAWLER-DEMO-CLIP" + b"\0" * 80


def _new_code() -> str:
    return "".join(random.choice(_ALPHABET) for _ in range(4))


def _page(title: str, body: str) -> bytes:
    html = (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<title>{title}</title></head><body>{body}</body></html>"
    )
    return html.encode("utf-8")


class DemoSite:
    """只在 127.0.0.1 上提供演示页。验证码答案只留在进程里，不写进 HTML。"""

    def __init__(self) -> None:
        self.code = _new_code()
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def origin(self) -> str:
        if self._httpd is None:
            return ""
        host, port = self._httpd.server_address[:2]
        return f"http://{host}:{port}"

    def start(self) -> str:
        site = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args) -> None:
                return

            def _send(self, status: int, body: bytes, content_type: str, extra=None) -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                for key, value in extra or []:
                    self.send_header(key, value)
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:  # noqa: N802
                parsed = urlparse(self.path)
                path = parsed.path
                query = parse_qs(parsed.query)
                if path == "/captcha.svg":
                    svg = (
                        "<svg xmlns='http://www.w3.org/2000/svg' width='160' height='48'>"
                        "<rect width='160' height='48' fill='#0f172a'/>"
                        f"<text x='16' y='34' fill='#f8fafc' font-size='28' "
                        f"font-family='monospace'>{site.code}</text></svg>"
                    )
                    self._send(200, svg.encode("utf-8"), "image/svg+xml")
                    return
                if path == "/media/missing.mp4":
                    self._send(404, b"missing", "text/plain")
                    return
                if path == "/media/clip.mp4":
                    self._send(200, _CLIP, "application/octet-stream")
                    return
                if path == "/do-login":
                    user = (query.get("user") or [""])[0]
                    password = (query.get("password") or [""])[0]
                    code = (query.get("code") or [""])[0]
                    if user and password and code == site.code:
                        self._send(302, b"", "text/plain", [("Location", "/home")])
                    else:
                        self._send(302, b"", "text/plain", [("Location", "/?e=1")])
                    return
                if path == "/home":
                    body = (
                        "<main id='overview'>"
                        "<h1>演示主页</h1>"
                        "<p>栏目：推荐、订阅、历史。可播放视频 1 部。</p>"
                        "<a id='search-go' href='/watch'>搜索目标视频</a>"
                        "</main>"
                        "<div id='notice' role='dialog' aria-modal='true' "
                        "style='position:fixed;inset:0;background:#111;color:#fff;"
                        "z-index:20;padding:24px'>"
                        "<p>登录后的公告</p>"
                        "<button id='close-notice' type='button'>关闭公告</button>"
                        "</div>"
                        "<script>document.getElementById('close-notice').onclick=function(){"
                        "document.getElementById('notice').style.display='none';};</script>"
                    )
                    self._send(200, _page("演示主页", body), "text/html; charset=utf-8")
                    return
                if path == "/watch":
                    body = (
                        "<main id='overview'>"
                        "<h1>目标视频</h1>"
                        "<p>从主页搜索进入。栏目：推荐、订阅、历史。可播放视频 1 部。</p>"
                        "<video id='player' src='/media/missing.mp4'></video>"
                        "<a id='direct-file' href='/media/clip.mp4'>直链文件</a>"
                        "</main>"
                    )
                    self._send(200, _page("目标视频", body), "text/html; charset=utf-8")
                    return
                err = "<p id='login-err'>验证码不对</p>" if query.get("e") else ""
                body = (
                    "<div id='ad' style='position:fixed;inset:0;background:#000;color:#fff;"
                    "padding:24px'>"
                    "<p>广告</p><button id='close-ad' type='button'>关闭广告</button></div>"
                    "<form id='login-form' action='/do-login' method='get'>"
                    "<input id='user' name='user' placeholder='账号'/>"
                    "<input id='password' name='password' type='password' placeholder='密码'/>"
                    "<img id='captcha' alt='captcha' src='/captcha.svg'/>"
                    "<input id='code' name='code' placeholder='验证码'/>"
                    f"{err}"
                    "<button id='login' type='submit'>登录</button>"
                    "</form>"
                    "<script>document.getElementById('close-ad').onclick=function(){"
                    "document.getElementById('ad').style.display='none';};</script>"
                )
                self._send(200, _page("登录", body), "text/html; charset=utf-8")

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        return self.origin

    def stop(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
