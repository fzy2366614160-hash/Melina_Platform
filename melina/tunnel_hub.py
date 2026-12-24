"""隧道：家里的业务后端带口令连上来，网站把业务请求转过去。"""

from __future__ import annotations

import asyncio
import os
import uuid
from typing import Any, Dict, List, Optional, Set

from fastapi import HTTPException, Request, WebSocket
from fastapi.responses import Response
from starlette.websockets import WebSocketDisconnect

from settings import DEBUG_HTTP_FORWARD, DEBUG_TUNNEL_CONNECT, HTTP_TUNNEL_TIMEOUT_SEC
from tunnel_protocol import TYPE_ERROR, TYPE_HTTP_RES, encode_body, decode_body, http_req_message

_SKIP_REQUEST_HEADERS: Set[str] = {
    "host",
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
    "content-length",
    "authorization",
    "x-melina-user",
    "x-melina-role",
    "x-llm-tunnel",
}

_SKIP_RESPONSE_HEADERS: Set[str] = {"connection", "keep-alive", "transfer-encoding", "content-length"}


def agent_token() -> str:
    return os.getenv("TUNNEL_AGENT_TOKEN", "").strip()


class TunnelHub:
    def __init__(self) -> None:
        self._ws: Optional[WebSocket] = None
        self._lock = asyncio.Lock()
        self._pending: Dict[str, asyncio.Future] = {}

    def connected(self) -> bool:
        return self._ws is not None

    async def register_agent(self, ws: WebSocket) -> None:
        async with self._lock:
            if self._ws is not None:
                try:
                    await self._ws.close(code=4000)
                except Exception:
                    pass
            self._ws = ws
            self._fail_all(RuntimeError("tunnel replaced"))
            if DEBUG_TUNNEL_CONNECT:
                print("[melina] 远程后端已挂上", flush=True)

    async def unregister_agent(self, ws: WebSocket) -> None:
        async with self._lock:
            if self._ws is ws:
                self._ws = None
            self._fail_all(RuntimeError("tunnel disconnected"))
            if DEBUG_TUNNEL_CONNECT:
                print("[melina] 远程后端已断开", flush=True)

    def _fail_all(self, exc: BaseException) -> None:
        for fut in list(self._pending.values()):
            if not fut.done():
                fut.set_exception(exc)
        self._pending.clear()

    async def agent_reader_loop(self, ws: WebSocket) -> None:
        try:
            while True:
                msg = await ws.receive_json()
                mtype = msg.get("type")
                if mtype == TYPE_HTTP_RES:
                    fut = self._pending.get(str(msg.get("id") or ""))
                    if fut and not fut.done():
                        fut.set_result(msg)
                elif mtype == TYPE_ERROR:
                    fut = self._pending.get(str(msg.get("id") or ""))
                    err = RuntimeError(str(msg.get("message") or "agent error"))
                    if fut and not fut.done():
                        fut.set_exception(err)
        except WebSocketDisconnect:
            pass
        finally:
            async with self._lock:
                if self._ws is ws:
                    self._ws = None
                self._fail_all(RuntimeError("tunnel closed"))

    async def forward_http(self, request: Request, user: Optional[Dict[str, Any]] = None) -> Response:
        async with self._lock:
            ws = self._ws
        if ws is None:
            raise HTTPException(status_code=503, detail="tunnel agent offline")
        rid = str(uuid.uuid4())
        loop = asyncio.get_running_loop()
        fut: asyncio.Future = loop.create_future()
        async with self._lock:
            if self._ws is not ws:
                raise HTTPException(status_code=503, detail="tunnel agent offline")
            self._pending[rid] = fut
        body = await request.body()
        headers: List[List[str]] = []
        for key, value in request.headers.items():
            if key.lower() in _SKIP_REQUEST_HEADERS:
                continue
            headers.append([key, value])
        if user:
            headers.append(["X-Melina-User", str(user.get("username") or "")])
            headers.append(["X-Melina-Role", str(user.get("role") or "user")])
        payload = http_req_message(
            rid,
            request.method,
            request.url.path,
            request.url.query or "",
            headers,
            encode_body(body),
        )
        try:
            await ws.send_json(payload)
            raw = await asyncio.wait_for(fut, timeout=HTTP_TUNNEL_TIMEOUT_SEC)
        except asyncio.TimeoutError:
            async with self._lock:
                self._pending.pop(rid, None)
            raise HTTPException(status_code=504, detail="tunnel timeout") from None
        except Exception:
            async with self._lock:
                self._pending.pop(rid, None)
            raise
        else:
            async with self._lock:
                self._pending.pop(rid, None)
        status = int(raw.get("status") or 502)
        out_headers = []
        for pair in raw.get("headers") or []:
            if not isinstance(pair, (list, tuple)) or len(pair) < 2:
                continue
            name, val = str(pair[0]), str(pair[1])
            if name.lower() in _SKIP_RESPONSE_HEADERS:
                continue
            out_headers.append((name, val))
        content = decode_body(str(raw.get("body_b64") or ""))
        hdr = dict(out_headers)
        hdr["X-LLM-Proxy"] = "melina"
        hdr["X-LLM-Via"] = "ws-tunnel"
        if DEBUG_HTTP_FORWARD:
            print(f"[melina] 转发 {request.method} {request.url.path}", flush=True)
        return Response(content=content, status_code=status, headers=hdr)
