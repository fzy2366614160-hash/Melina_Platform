# -*- coding: utf-8 -*-
"""
从已克隆的开源词表仓库生成固定单词本数据 word_books.json。

来源（均为开源大纲词表，仅取单词，不取释义）：
- mahavivo/english-wordlists : CET4 / CET6 / TOEFL / GRE
- mahavivo/english-wordlists : 英语专业星标八级词汇.txt  (TEM8 专八)
- fanhongtao/IELTS           : IELTS Word List.txt        (雅思)

生成结构：
{
  "version": 1,
  "books": [
    {"id": "cet4", "name": "大学英语四级", "source": "...", "words": ["abandon", ...]},
    ...
  ]
}
单词本为固定列表（定死的），只在应用首次构建时生成一次。
"""
import json
import os
import re

BASE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(BASE, "_src")

BOOKS = [
    ("cet4", "大学英语四级", "mahavivo/CET4_edited.txt"),
    ("cet6", "大学英语六级", "mahavivo/CET6_edited.txt"),
    ("tem8", "英语专业八级 (TEM8)", "mahavivo/英语专业星标八级词汇.txt"),
    ("ielts", "雅思 (IELTS)", "ielts/IELTS Word List.txt"),
    ("toefl", "托福 (TOEFL)", "mahavivo/TOEFL_abridged.txt"),
    ("gre", "GRE", "mahavivo/GRE_abridged.txt"),
]

# 词性标记（用于无音标列表判断是否为有效词条行）
_POS_RE = re.compile(
    r"\b(art|v|vi|vt|n|adj|adv|prep|conj|pron|num|int|abbr|sb|sth|aux)\s*\.",
    re.IGNORECASE,
)
# 合法词头：英文开头，可含连字符/撇号/点/下划线
_HEAD_RE = re.compile(r"^[A-Za-z][A-Za-z'._-]*$")


def extract_headword(line: str):
    s = line.strip()
    if not s:
        return None
    # 1) 优先按音标定界符 [ 或 / 切出词头
    m = re.match(r"^(.*?)\s*[\/\[]", s)
    if m:
        hw = m.group(1).strip()
    else:
        # 2) 无音标：词头=首个空白切分；剩余部分必须含词性标记
        parts = s.split(None, 1)
        hw = parts[0]
        rest = parts[1] if len(parts) > 1 else ""
        if not _POS_RE.search(rest):
            return None
    # 清洗：去首尾引号、星标、空白
    hw = hw.strip().strip('"').strip("'").strip("*").strip()
    if not hw:
        return None
    # 单字母且全大写 → 章节字母(A/B/C)，跳过
    if len(hw) == 1 and hw.isupper():
        return None
    if not _HEAD_RE.match(hw):
        return None
    return hw


def parse_book(rel_path: str):
    p = os.path.join(SRC, rel_path)
    words = []
    seen = set()
    total = 0
    with open(p, encoding="utf-8-sig", errors="ignore") as f:
        for raw in f:
            hw = extract_headword(raw)
            if not hw:
                continue
            total += 1
            key = hw.lower()
            if key in seen:
                continue
            seen.add(key)
            words.append(hw)
    return words, total


def main() -> None:
    out_books = []
    for bid, name, rel in BOOKS:
        words, total = parse_book(rel)
        out_books.append(
            {
                "id": bid,
                "name": name,
                "source": rel,
                "count": len(words),
                "words": words,
            }
        )
        print(f"{bid:6s} {name:20s} 解析行={total:5d}  去重后单词={len(words):5d}")
    out = {"version": 1, "books": out_books}
    dest = os.path.join(BASE, "word_books.json")
    with open(dest, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    total_words = sum(b["count"] for b in out_books)
    print(f"\n已写出 {dest}  共 {len(out_books)} 本，总单词 {total_words}")


if __name__ == "__main__":
    main()
