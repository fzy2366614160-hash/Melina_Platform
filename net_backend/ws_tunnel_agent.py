"""
在家用 PC 上运行：与公网 proxy_server 建立 WebSocket，把隧道里的 HTTP 请求转发到本机 FastAPI。

推荐入口：``python net_backend/run.py``（同进程后台线程启动本模块）。
本地应用 ``python local/run.py`` 不挂隧道。
也可单独：``python ws_tunnel_agent.py``（cwd 需为 backend/）。

环境变量：
  TUNNEL_PROXY_WS_URL  例如 ws://melina.com.cn/ws/tunnel-agent 或 wss://...
  TUNNEL_AGENT_TOKEN   与服务器 TUNNEL_AGENT_TOKEN 一致
  LOCAL_BACKEND_URL    默认 http://127.0.0.1:8765
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from typing import Any, Dict, List

import httpx
import websockets

from tunnel_protocol import (
    TYPE_HTTP_REQ,
    decode_body,
    encode_body,
    error_message,
    hello_message,
    http_res_message,
)

_SKIP_REQ_HEADERS = {
    "host",
    "connection",
    "content-length",
}

# 发给本机后端的固定头，便于后端与调试日志识别「经 WS 隧道」
_TUNNEL_INJECT_HEADER = ("X-LLM-Tunnel", "ws-tunnel-agent")


def _local_url() -> str:
    return os.getenv("LOCAL_BACKEND_URL", "http://127.0.0.1:8765").rstrip("/")


def _ws_url() -> str:
    u = os.getenv("TUNNEL_PROXY_WS_URL", "").strip()
    if not u:
        print("缺少环境变量 TUNNEL_PROXY_WS_URL", file=sys.stderr)
        sys.exit(2)
    return u


def _token() -> str:
    t = os.getenv("TUNNEL_AGENT_TOKEN", "").strip()
    if not t:
        print("缺少环境变量 TUNNEL_AGENT_TOKEN", file=sys.stderr)
        sys.exit(2)
    return t


def _pairs_to_httpx_headers(pairs: Any) -> httpx.Headers:
    out: List[tuple[str, str]] = []
    if isinstance(pairs, list):
        for pair in pairs:
            if isinstance(pair, (list, tuple)) and len(pair) >= 2:
                k, v = str(pair[0]), str(pair[1])
                if k.lower() in _SKIP_REQ_HEADERS:
                    continue
                out.append((k, v))
    return httpx.Headers(out)


async def _handle_http_req(client: httpx.AsyncClient, msg: Dict[str, Any]) -> Dict[str, Any]:
    rid = str(msg.get("id") or "")
    method = str(msg.get("method") or "GET").upper()
    path = str(msg.get("path") or "/")
    query = str(msg.get("query") or "")
    url = f"{_local_url()}{path}"
    if query:
        url = f"{url}?{query}"
    headers = _pairs_to_httpx_headers(msg.get("headers"))
    headers = httpx.Headers(list(headers.multi_items()) + [_TUNNEL_INJECT_HEADER])
    body = decode_body(str(msg.get("body_b64") or ""))
    try:
        r = await client.request(method, url, headers=headers, content=body, timeout=120.0)
    except httpx.RequestError as e:
        return error_message(rid, "upstream_error", str(e))
    res_headers: List[List[str]] = []
    for k, v in r.headers.multi_items():
        lk = k.lower()
        if lk in ("transfer-encoding", "connection", "content-length"):
            continue
        res_headers.append([k, v])
    return http_res_message(rid, r.status_code, res_headers, encode_body(r.content))


async def agent_loop() -> None:
    url = _ws_url()
    token = _token()
    delay = 1.0
    max_delay = 60.0
    async with httpx.AsyncClient(follow_redirects=True) as client:
        while True:
            try:
                async with websockets.connect(
                    url, ping_interval=20, ping_timeout=120, max_size=80 * 1024 * 1024,
                ) as ws:
                    delay = 1.0
                    await ws.send(json.dumps(hello_message(token)))
                    if os.getenv("TUNNEL_AGENT_DEBUG", "").strip() in ("1", "true", "yes"):
                        print(f"[ws_tunnel_agent] 已连接 {url}，转发目标 {_local_url()}", flush=True)
                    async for raw in ws:
                        if isinstance(raw, (bytes, bytearray)):
                            raw = raw.decode("utf-8", errors="replace")
                        try:
                            msg = json.loads(raw)
                        except json.JSONDecodeError:
                            continue
                        if msg.get("type") != TYPE_HTTP_REQ:
                            continue
                        res = await _handle_http_req(client, msg)
                        await ws.send(json.dumps(res))
            except (websockets.ConnectionClosed, OSError, asyncio.TimeoutError):
                pass
            except Exception as exc:
                hint = ""
                text = str(exc)
                if "奇安信" in text or "入网检查" in text or "InvalidStatus" in text:
                    hint = "（疑似入网认证/代理拦截 WebSocket，隧道不可用；可设 LLM_BACKEND_DIRECT=1 让桌面直连本机 backend）"
                print(f"[ws_tunnel_agent] {exc!r}{hint}，{delay:.0f}s 后重连", file=sys.stderr)
            await asyncio.sleep(delay)
            delay = min(max_delay, delay * 2)


def main() -> None:
    asyncio.run(agent_loop())


if __name__ == "__main__":
    main()
