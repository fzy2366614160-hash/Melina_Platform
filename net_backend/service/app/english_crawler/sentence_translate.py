"""有道整句翻译（lj-title 策略）。"""

from __future__ import annotations

from urllib.parse import quote


def translate_sentence_youdao(sentence: str, *, timeout_sec: float = 15.0) -> str:
    text = (sentence or "").strip()
    if not text:
        return ""
    try:
        import httpx
        from bs4 import BeautifulSoup  # type: ignore
    except ImportError:
        return ""

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Referer": "https://dict.youdao.com/",
    }
    url = f"https://dict.youdao.com/result?word={quote(text)}&lang=en"
    try:
        resp = httpx.get(url, headers=headers, timeout=timeout_sec, follow_redirects=True)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")
    except Exception:
        return ""

    lj_title = soup.find(class_="lj-title")
    if lj_title:
        out = lj_title.get_text(strip=True)
        if out:
            return out

    basic_ul = soup.find("ul", class_="basic")
    if basic_ul:
        out = basic_ul.get_text(" ", strip=True)
        if out:
            return out

    trans = soup.select_one(".trans-container")
    if trans:
        out = trans.get_text(" ", strip=True)
        if out:
            return out
    return ""
