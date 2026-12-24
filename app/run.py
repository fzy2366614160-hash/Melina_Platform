"""app 应用入口。单独的移动端，不放在 Melina 里。

用法（在仓库根目录）：
  python app/run.py

默认只监听 127.0.0.1:8780。页面由本进程提供，接口转到 Melina。
"""

from __future__ import annotations

import os
from pathlib import Path

import httpx
import uvicorn
from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse

_HERE = Path(__file__).resolve().parent
_SITE = _HERE / "site"
_MELINA = os.getenv("MELINA_AUTH_BASE", "http://127.0.0.1").rstrip("/")

app = FastAPI(title="Melina app", version="0.1.1")


def _site_file(name: str) -> FileResponse:
    path = (_SITE / name).resolve()
    if _SITE.resolve() not in path.parents or not path.is_file():
        return FileResponse(_SITE / "m.html")
    return FileResponse(path)


@app.get("/")
@app.get("/m")
def mobile_page():
    return FileResponse(_SITE / "m.html")


@app.get("/m.js")
def mobile_js():
    return _site_file("m.js")


@app.get("/m.css")
def mobile_css():
    return _site_file("m.css")


@app.api_route("/api/{full_path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"])
async def proxy_api(full_path: str, request: Request) -> Response:
    url = f"{_MELINA}/api/{full_path}"
    if request.url.query:
        url += "?" + request.url.query
    headers = {
        key: value
        for key, value in request.headers.items()
        if key.lower() not in {"host", "content-length"}
    }
    body = await request.body()
    async with httpx.AsyncClient(timeout=120.0) as client:
        upstream = await client.request(request.method, url, headers=headers, content=body)
    excluded = {"content-encoding", "transfer-encoding", "content-length", "connection"}
    out_headers = {key: value for key, value in upstream.headers.items() if key.lower() not in excluded}
    return Response(content=upstream.content, status_code=upstream.status_code, headers=out_headers)


def main() -> None:
    host = os.getenv("APP_HOST", "127.0.0.1")
    port = int(os.getenv("APP_PORT", "8780"))
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise SystemExit("移动端默认只监听本机。不要把这个端口暴露到公网。")
    print(f"[app] 移动端 http://{host}:{port}/", flush=True)
    uvicorn.run(app, host=host, port=port, reload=False)


if __name__ == "__main__":
    main()
