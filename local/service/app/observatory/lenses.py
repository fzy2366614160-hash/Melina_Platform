"""望远镜文件在订阅目录旁的 lenses.json。抓取只读当前镜头。"""

from __future__ import annotations

import json
import os
from datetime import datetime
from typing import Any, Dict, List

from app.observatory.sources import _subscriptions_path


def _mod():
    from app.agent.shared_modules import load

    return load("observatory_lens")


def lenses_path() -> str:
    return os.path.join(os.path.dirname(_subscriptions_path()), "lenses.json")


def load_document() -> Dict[str, Any]:
    return _mod().load_lenses(lenses_path())


def load_active_lens() -> Dict[str, Any]:
    return _mod().active_lens(load_document())


def record_source_results(logs: List[Dict[str, Any]]) -> None:
    """把每源成功/失败写回 subscriptions.json。跳过熔断跳过的记录。"""
    path = _subscriptions_path()
    if not logs or not os.path.isfile(path):
        return
    try:
        with open(path, "r", encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return
    if not isinstance(raw, dict):
        return
    subs = raw.get("subscriptions")
    if not isinstance(subs, list):
        return
    mod = _mod()
    now = datetime.now().isoformat(timespec="seconds")
    changed = False
    for log in logs:
        if not isinstance(log, dict) or log.get("skipped"):
            continue
        if "ok" not in log:
            continue
        sid = str(log.get("id") or "").strip()
        url = str(log.get("url") or "").strip().casefold()
        lens_id = str(log.get("lens_id") or "").strip()
        if not sid and not url:
            continue
        for sub in subs:
            if not isinstance(sub, dict):
                continue
            same_id = bool(sid) and str(sub.get("id") or "") == sid
            same_url = bool(url) and str(sub.get("url") or "").strip().casefold() == url
            if not same_id and not same_url:
                continue
            if same_url and not same_id and lens_id and mod.subscription_lens_id(sub) != lens_id:
                continue
            mod.apply_fetch_result(sub, bool(log.get("ok")), str(log.get("error") or ""), now)
            changed = True
            break
    if not changed:
        return
    try:
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(raw, handle, ensure_ascii=False, indent=2)
    except OSError:
        return
