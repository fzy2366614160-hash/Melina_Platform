"""dictionaryapi.dev 公开词典。

有道被限流时用它顶上释义和英文例句。这是另一个站点的正常查询，不伪装成有道。
"""

from __future__ import annotations

import threading
import time
from typing import Any, Dict, List, Optional
from urllib.parse import quote

_lock = threading.Lock()
_last_ts = 0.0


def fetch_free_dictionary(lemma: str) -> Optional[Dict[str, Any]]:
    text = (lemma or "").strip()
    if not text or " " in text:
        return None
    try:
        import httpx
    except ImportError:
        return None
    global _last_ts
    with _lock:
        wait = 1.5 - (time.time() - _last_ts)
        if wait > 0:
            time.sleep(wait)
        _last_ts = time.time()
    try:
        resp = httpx.get(
            f"https://api.dictionaryapi.dev/api/v2/entries/en/{quote(text)}",
            timeout=8.0,
            headers={"Accept": "application/json"},
        )
    except Exception:
        return None
    if resp.status_code != 200:
        return None
    try:
        payload = resp.json()
    except Exception:
        return None
    if not isinstance(payload, list) or not payload or not isinstance(payload[0], dict):
        return None
    entry = payload[0]
    meanings: List[Dict[str, Any]] = []
    examples: List[Dict[str, str]] = []
    seen_ex = set()
    for block in entry.get("meanings") or []:
        if not isinstance(block, dict):
            continue
        pos = str(block.get("partOfSpeech") or "").strip()
        for item in block.get("definitions") or []:
            if not isinstance(item, dict):
                continue
            definition = str(item.get("definition") or "").strip()
            if definition and len(meanings) < 6:
                meanings.append(
                    {
                        "pos": pos,
                        "definition": definition,
                        "frequency_rank": len(meanings) + 1,
                        "examples": [],
                    }
                )
            example = str(item.get("example") or "").strip()
            key = example.lower()
            if example and key not in seen_ex and len(examples) < 6:
                seen_ex.add(key)
                examples.append({"en": example, "zh": "", "source": "dictionaryapi"})
    if not meanings:
        return None
    phonetic = str(entry.get("phonetic") or "").strip()
    return {
        "lemma": text,
        "phonetic_us": phonetic,
        "phonetic_uk": phonetic,
        "pos_summary": " / ".join(dict.fromkeys(m["pos"] for m in meanings if m.get("pos")))[:80],
        "meanings": meanings,
        "examples": examples,
        "examples_filled": True,
        "source": "dictionaryapi",
        "notes": "有道暂时限流，这条释义来自公开英文词典",
    }
