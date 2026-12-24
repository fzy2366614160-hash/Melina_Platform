"""把本机数据目录按指纹交给 Melina。没变的文件不传。"""

from __future__ import annotations

import os
import threading
from typing import Dict, List, Optional

import httpx

from app.common.auth_session import authorization_headers
from app.common.backend_http_base import auth_http_base, backend_http_base
from app.common.shared_modules import load

_UPLOAD_LOCK = threading.Lock()
_UPLOAD_TIMER: Optional[threading.Timer] = None
_UPLOAD_DELAY_SEC = 2.5


def _files(root: str) -> List[Dict[str, object]]:
    return load("data_fingerprint").fingerprint_tree(root)


def _auth() -> Dict[str, str]:
    headers = authorization_headers()
    if not headers:
        raise RuntimeError("先登录，再同步数据")
    return headers


def _check(response: httpx.Response) -> None:
    """把接口返回的说明拿出来。httpx 自带的句子只有状态码和文档链接。"""
    if response.is_success:
        return
    detail = ""
    try:
        body = response.json()
    except Exception:
        body = None
    if isinstance(body, dict):
        detail = str(body.get("detail") or "").strip()
    if not detail:
        text = response.text.strip()
        if text and text != "Internal Server Error":
            detail = text[:300]
    if detail:
        raise RuntimeError(detail)
    raise RuntimeError(f"同步没有完成（{response.status_code}）。")


_UPLOAD_WORKSPACE: Optional[Dict] = None


def schedule_english_cloud_upload(workspace: Dict, delay_sec: Optional[float] = None) -> None:
    """英语工作区改完后，经 Melina 转到云端后端保存。Melina 只转发，不作为最终存放处。"""
    global _UPLOAD_TIMER, _UPLOAD_WORKSPACE
    if not isinstance(workspace, dict):
        return
    wait = _UPLOAD_DELAY_SEC if delay_sec is None else max(0.0, float(delay_sec))
    with _UPLOAD_LOCK:
        _UPLOAD_WORKSPACE = dict(workspace)
        if _UPLOAD_TIMER is not None:
            _UPLOAD_TIMER.cancel()
        timer = threading.Timer(wait, _run_scheduled_english_upload)
        timer.daemon = True
        _UPLOAD_TIMER = timer
        timer.start()


def upload_english_workspace_to_cloud(workspace: Dict) -> Dict:
    """PUT /api/english-learning-workspace 到 Melina。Melina 经隧道交给 net_backend 落盘。"""
    headers = _auth()
    base = auth_http_base().rstrip("/")
    with httpx.Client(timeout=60.0) as client:
        response = client.put(
            base + "/api/english-learning-workspace",
            headers=headers,
            json={"data": workspace if isinstance(workspace, dict) else {}},
        )
        _check(response)
        body = response.json()
    return body if isinstance(body, dict) else {}


def _run_scheduled_english_upload() -> None:
    global _UPLOAD_TIMER, _UPLOAD_WORKSPACE
    with _UPLOAD_LOCK:
        workspace = _UPLOAD_WORKSPACE
        _UPLOAD_WORKSPACE = None
        _UPLOAD_TIMER = None
    if not isinstance(workspace, dict):
        return
    try:
        if not authorization_headers():
            return
        upload_english_workspace_to_cloud(workspace)
    except Exception:
        return


def upload_data(root: str) -> str:
    files = _files(root)
    base = auth_http_base().rstrip("/")
    headers = _auth()
    with httpx.Client(timeout=120.0) as client:
        begun = client.post(base + "/api/sync/mailbox/begin", headers=headers, json={"files": files})
        _check(begun)
        missing = set(begun.json().get("missing") or [])
        fingerprint = load("data_fingerprint")
        for item in files:
            sha = str(item["sha256"])
            if sha not in missing:
                continue
            path = fingerprint.destination_for(root, str(item["path"]))
            with open(path, "rb") as handle:
                sent = client.put(base + "/api/sync/mailbox/blob/" + sha, headers=headers, content=handle.read())
            _check(sent)
        done = client.post(base + "/api/sync/mailbox/commit", headers=headers)
        _check(done)
        revision = int(done.json().get("revision") or 0)
    total = sum(int(item["size"]) for item in files)
    return f"已保存到 Melina，版本 {revision}，{len(files)} 个文件，约 {total // (1024 * 1024)} MB。同一账号的其他电脑可以从 Melina 下载。"


def download_data(root: str) -> str:
    headers = _auth()
    base = auth_http_base().rstrip("/")
    with httpx.Client(timeout=120.0) as client:
        remote = client.get(base + "/api/sync/mailbox/manifest", headers=headers)
        _check(remote)
        manifest = remote.json()
        if int(manifest.get("revision") or 0) <= 0:
            return "Melina 上还没有这个账号的数据包。"
        if manifest.get("stored"):
            _write_files(client, root, manifest, base + "/api/sync/mailbox/blob/", headers)
            return f"已从 Melina 下载版本 {manifest.get('revision')}。这份仍留在云端，供同一账号的其他电脑使用。"
        home = backend_http_base().rstrip("/")
        archived = client.get(home + "/api/sync/archive/manifest", headers=headers)
        if archived.status_code != 200:
            return "Melina 上这份数据包已经不在了，本地后端也还没准备好，稍后再下载。"
        body = archived.json()
        if int(body.get("revision") or 0) < int(manifest.get("revision") or 0):
            return "本地后端还没接完这一份，稍后再下载。"
        _write_files(client, root, body, home + "/api/sync/archive/blob/", headers)
        return f"已从本地后端下载版本 {body.get('revision')}。"


def _write_files(client: httpx.Client, root: str, manifest: Dict, url_prefix: str, headers: Dict[str, str]) -> None:
    fingerprint = load("data_fingerprint")
    os.makedirs(root, exist_ok=True)
    for item in manifest.get("files") or []:
        if not isinstance(item, dict):
            continue
        dest = fingerprint.destination_for(root, str(item.get("path") or ""))
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        sha = str(item.get("sha256") or "")
        response = client.get(url_prefix + sha, headers=headers)
        _check(response)
        temp = dest + ".syncpartial"
        with open(temp, "wb") as handle:
            handle.write(response.content)
        os.replace(temp, dest)
