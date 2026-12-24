"""与家用 PC 上 ws_tunnel_agent 共用的 JSON 消息类型（勿改字段名，需两端一致）。"""

from __future__ import annotations

import base64
from typing import Any, Dict, List, Optional

TYPE_HELLO = "hello"
TYPE_HTTP_REQ = "http_req"
TYPE_HTTP_RES = "http_res"
TYPE_ERROR = "error"


def encode_body(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def decode_body(b64: str) -> bytes:
    if not b64:
        return b""
    return base64.b64decode(b64.encode("ascii"))


def hello_message(token: str) -> Dict[str, Any]:
    return {"type": TYPE_HELLO, "token": token}


def http_req_message(
    rid: str,
    method: str,
    path: str,
    query: str,
    headers: List[List[str]],
    body_b64: str,
) -> Dict[str, Any]:
    return {
        "type": TYPE_HTTP_REQ,
        "id": rid,
        "method": method,
        "path": path,
        "query": query or "",
        "headers": headers,
        "body_b64": body_b64,
    }


def http_res_message(rid: str, status: int, headers: List[List[str]], body_b64: str) -> Dict[str, Any]:
    return {
        "type": TYPE_HTTP_RES,
        "id": rid,
        "status": status,
        "headers": headers,
        "body_b64": body_b64,
    }


def error_message(rid: Optional[str], code: str, message: str) -> Dict[str, Any]:
    out: Dict[str, Any] = {"type": TYPE_ERROR, "code": code, "message": message}
    if rid:
        out["id"] = rid
    return out
