"""英语爬虫任务：生成代码只落盘，确认后才由独立进程运行。

子进程只许向 stdout 打 JSON。写文件、访问名单外的域名，由 runner 拒绝。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import textwrap
import uuid
from datetime import datetime
from typing import Any, Dict, List
from urllib.parse import urlparse


def job_root(data_dir: str) -> str:
    return os.path.join(data_dir, "english_crawler", "generated")


def result_path(data_dir: str, job_id: str) -> str:
    folder = os.path.join(data_dir, "english_crawler", "results")
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, f"{job_id}.jsonl")


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _host(url: str) -> str:
    return (urlparse(str(url or "")).hostname or "").lower()


def propose_source(url: str) -> str:
    """规则生成的 crawl(fetch)。对话模型可以改这段文字，但改完必须重新确认。"""
    target = str(url or "").strip()
    return textwrap.dedent(
        f"""\
        def crawl(fetch):
            html = fetch({target!r})
            import re
            text = re.sub(r"<[^>]+>", " ", html)
            text = re.sub(r"\\s+", " ", text)
            items = []
            for sentence in re.findall(r"[A-Z][^.?]{{12,180}}[.?!]", text):
                items.append({{"title": sentence[:80], "url": {target!r}, "body_text": sentence}})
                if len(items) >= 30:
                    break
            return items
        """
    )


def create_job(data_dir: str, url: str, source: str = "") -> Dict[str, Any]:
    target = str(url or "").strip()
    host = _host(target)
    if not host or urlparse(target).scheme not in ("http", "https"):
        return {"ok": False, "error": "需要一个 http(s) 网址"}
    code = source.strip() or propose_source(target)
    if "def crawl(" not in code:
        return {"ok": False, "error": "代码里要有 crawl(fetch)"}
    job_id = uuid.uuid4().hex[:12]
    folder = os.path.join(job_root(data_dir), job_id)
    os.makedirs(folder, exist_ok=True)
    digest = hashlib.sha256(code.encode("utf-8")).hexdigest()
    with open(os.path.join(folder, "crawler.py"), "w", encoding="utf-8") as fh:
        fh.write(code if code.endswith("\n") else code + "\n")
    meta = {
        "id": job_id,
        "url": target,
        "allowed_hosts": [host],
        "created_at": _now(),
        "status": "pending_review",
        "code_sha256": digest,
    }
    with open(os.path.join(folder, "job.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, ensure_ascii=False, indent=2)
    return {"ok": True, "job": meta, "code": code, "dir": folder}


def read_job(data_dir: str, job_id: str) -> Dict[str, Any]:
    folder = os.path.join(job_root(data_dir), job_id)
    meta_path = os.path.join(folder, "job.json")
    code_path = os.path.join(folder, "crawler.py")
    if not os.path.isfile(meta_path):
        return {"ok": False, "error": "没有这个任务"}
    with open(meta_path, "r", encoding="utf-8") as fh:
        meta = json.load(fh)
    code = ""
    if os.path.isfile(code_path):
        with open(code_path, "r", encoding="utf-8") as fh:
            code = fh.read()
    meta["code_matches"] = hashlib.sha256(code.encode("utf-8")).hexdigest() == meta.get("code_sha256")
    return {"ok": True, "job": meta, "code": code, "dir": folder}


def run_job(data_dir: str, job_id: str, timeout_sec: int = 120) -> Dict[str, Any]:
    loaded = read_job(data_dir, job_id)
    if not loaded.get("ok"):
        return loaded
    job = loaded["job"]
    if job.get("status") != "pending_review":
        return {"ok": False, "error": "这个任务不在待确认状态"}
    if not job.get("code_matches"):
        return {"ok": False, "error": "代码改过，需要重新生成并确认"}
    limit = max(5, min(600, int(timeout_sec or 120)))
    runner = os.path.join(os.path.dirname(__file__), "crawler_runner.py")
    env = {
        "PATH": os.environ.get("PATH", ""),
        "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
        "WINDIR": os.environ.get("WINDIR", ""),
        "PATHEXT": os.environ.get("PATHEXT", ""),
        "TEMP": os.environ.get("TEMP", ""),
        "TMP": os.environ.get("TMP", ""),
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUTF8": "1",
    }
    proc = subprocess.Popen(
        [sys.executable, "-I", runner, loaded["dir"]],
        cwd=loaded["dir"],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        stdout, stderr = proc.communicate(timeout=limit)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        _mark(loaded["dir"], job, "timeout")
        return {"ok": False, "error": "超时，进程已结束", "status": "timeout"}
    items = _accept_lines(stdout, set(job.get("allowed_hosts") or []))
    out = result_path(data_dir, job_id)
    with open(out, "w", encoding="utf-8") as fh:
        for item in items:
            fh.write(json.dumps(item, ensure_ascii=False) + "\n")
    status = "done" if proc.returncode == 0 else "failed"
    _mark(loaded["dir"], job, status)
    return {
        "ok": proc.returncode == 0,
        "status": status,
        "count": len(items),
        "result": out,
        "stderr": (stderr or "")[:500],
    }


def _mark(folder: str, job: Dict[str, Any], status: str) -> None:
    job["status"] = status
    job["finished_at"] = _now()
    with open(os.path.join(folder, "job.json"), "w", encoding="utf-8") as fh:
        json.dump(job, fh, ensure_ascii=False, indent=2)


def _accept_lines(stdout: str, allowed: set) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for line in (stdout or "").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        url = str(row.get("url") or "")
        if _host(url) not in allowed:
            continue
        body = str(row.get("body_text") or "").strip()
        if not body:
            continue
        items.append(
            {
                "id": uuid.uuid4().hex[:10],
                "title": str(row.get("title") or body[:80]),
                "url": url,
                "body_text": body,
                "source_kind": "scrape_site",
                "language": "en",
            }
        )
    return items


_SENTENCE = re.compile(r"[A-Z][^.?]{12,180}[.?!]")


def sentences_of(text: str) -> List[str]:
    return _SENTENCE.findall(text or "")
