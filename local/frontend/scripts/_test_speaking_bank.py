# -*- coding: utf-8 -*-
"""口语题库解析 + 合并逻辑离线测试（六类一级 / Part2 提示点 / 垃圾清洗）。"""
import re
import sys
import urllib.request
from collections import Counter

sys.path.insert(0, r"e:/Python/pythonProjectAI/LLM/pyside")
from app.apps.english_learning.widgets.speaking_app import (
    _parse_speaking_html, _DEFAULT_MARK, _BANK_TOPS, _BANK_CATS,
)
from app.apps.english_learning import model as elm

req = urllib.request.Request(
    "https://shishiapcs.github.io/esl-speaking-ielts-topics-updating/",
    headers={"User-Agent": "Mozilla/5.0"})
html = urllib.request.urlopen(req, timeout=30).read().decode("utf-8")
topics = _parse_speaking_html(html)
print("解析话题数:", len(topics))
print("按一级分布:", Counter(t["top"] for t in topics))
print("按热度分布:", Counter(t["heat"] for t in topics))
print("一级顺序:", _BANK_TOPS)
must = [t["title"] for t in topics if t["top"] == "必考题"]
print("必考:", must)

# Part 2&3 结构验证：题干 + hints + P3，且无分节标记/You should say
bad = []
for t in topics:
    for q in t["questions"]:
        txt = q["text"]
        if re.fullmatch(r"【Part\s*\d+】", txt) or txt.lower().rstrip(":") == "you should say":
            bad.append((t["title"], txt))
print("垃圾题目残留:", len(bad))
p2sample = next(t for t in topics if t["top"] == "人物类")
print("\n样例话题:", p2sample["title"])
for q in p2sample["questions"]:
    tag = {"part2": "[P2]", "part3": "[P3]"}.get(q.get("part"), "[  ]")
    print(" ", tag, q["text"][:70])
    for h in (q.get("hints") or []):
        print("      ·", h[:60])


# ── 模拟页面合并逻辑（纯数据验证）────────────────────────────────────────
def norm(t):
    return str(t or "").replace(_DEFAULT_MARK, "").strip()


def merge(cols, topics):
    tops = {str(n.get("title", "")): n for n in cols if isinstance(n, dict)}
    for t in _BANK_TOPS:
        if t not in tops:
            node = elm.default_speaking_node(t, is_top=True)
            node["source"] = "bank"
            cols.append(node)
            tops[t] = node
    legacy = tops.get("其他主题")
    if isinstance(legacy, dict):
        remain = []
        for ch in legacy.get("children") or []:
            if not isinstance(ch, dict):
                continue
            tt = norm(ch.get("title"))
            m = re.match(r"^\[(.+?)\]\s*(.*)$", tt)
            if m and m.group(1) in _BANK_CATS and m.group(2).strip():
                cat, bare = m.group(1), m.group(2).strip()
                tgt = tops[cat]
                dup = any(isinstance(x, dict) and norm(x.get("title")) == bare
                          for x in tgt.get("children") or [])
                if not dup:
                    ch["title"] = bare + _DEFAULT_MARK
                    tgt.setdefault("children", []).append(ch)
            else:
                remain.append(ch)
        legacy["children"] = remain
    # 必考旧数据清洗：误并入话题的句子卡小问 → 剔出（恢复为独立话题）
    must_titles = {t["title"] for t in topics if t["top"] == "必考题"}
    must_top = tops.get("必考题")
    if must_titles and isinstance(must_top, dict):
        for ch in must_top.get("children") or []:
            if not isinstance(ch, dict):
                continue
            ch["questions"] = [
                q for q in (ch.get("questions") or [])
                if not (isinstance(q, dict)
                        and str(q.get("text", "")).strip() in must_titles)]

    seen = set()
    added = heat_upd = q_added = 0
    for tp in topics:
        key = (tp["top"], tp["title"])
        seen.add(key)
        children = tops[tp["top"]].setdefault("children", [])
        existing = None
        for ch in children:
            if isinstance(ch, dict) and norm(ch.get("title")) == tp["title"]:
                existing = ch
                break
        if existing is None:
            ch = elm.default_speaking_node(tp["title"] + _DEFAULT_MARK, is_top=False)
            ch["heat"] = tp["heat"]
            ch["source"] = "bank"
            ch["questions"] = [
                {"id": elm.new_id("sq"), "text": q["text"],
                 "part": q.get("part", ""), "hints": list(q.get("hints") or [])}
                for q in tp["questions"]]
            children.append(ch)
            added += 1
            continue
        if existing.get("source") == "bank" or existing.get("heat"):
            old = str(existing.get("heat") or "")
            if old != "must" and old != tp["heat"]:
                existing["heat"] = tp["heat"]
                heat_upd += 1
        hint_texts = {h.strip() for q in tp["questions"] for h in (q.get("hints") or [])}
        cleaned = []
        for q in existing.get("questions") or []:
            if not isinstance(q, dict):
                continue
            txt = str(q.get("text", "")).strip()
            if re.fullmatch(r"【Part\s*\d+】", txt):
                continue
            if txt.lower().rstrip(":") == "you should say":
                continue
            if txt and txt in hint_texts:
                continue
            cleaned.append(q)
        for q in tp["questions"]:
            txt = q["text"].strip()
            if not txt:
                continue
            hit = next((x for x in cleaned if str(x.get("text", "")).strip() == txt), None)
            if hit is None:
                cleaned.append({"id": elm.new_id("sq"), "text": q["text"],
                                "part": q.get("part", ""),
                                "hints": list(q.get("hints") or [])})
                q_added += 1
            else:
                if q.get("part") and not hit.get("part"):
                    hit["part"] = q["part"]
                if q.get("hints") and not hit.get("hints"):
                    hit["hints"] = list(q["hints"])
        existing["questions"] = cleaned
    demoted = 0
    for top_title in _BANK_TOPS:
        top = tops.get(top_title)
        for ch in (top.get("children") or []):
            if not isinstance(ch, dict) or ch.get("source") != "bank":
                continue
            if str(ch.get("heat") or "") not in ("hot", "keep"):
                continue
            if (top_title, norm(ch.get("title"))) not in seen:
                ch["heat"] = "normal"
                demoted += 1
    return added, heat_upd, q_added, demoted


# 场景 1：模拟用户已有的旧版错误数据（其他主题 + 垃圾题目 + 必考续卡误并）
legacy_node = elm.default_speaking_node("其他主题", is_top=True)
old_topic = elm.default_speaking_node("[人物类] 包含动物的故事或书" + _DEFAULT_MARK, is_top=False)
old_topic["source"] = "bank"
old_topic["heat"] = "hot"
old_topic["questions"] = [
    {"id": "x1", "text": "【Part 2】"},
    {"id": "x2", "text": "Describe a story/book with animals in it"},
    {"id": "x3", "text": "You should say:"},
    {"id": "x4", "text": "What animals are in it"},
    {"id": "x5", "text": "【Part 3】"},
    {"id": "x6", "text": "Should schools teach children about animals?"},
]
legacy_node["children"] = [old_topic]
# 旧版必考：句子卡被并入 Hometown 的小问
must_node = elm.default_speaking_node("必考题", is_top=True)
hometown = elm.default_speaking_node("Hometown" + _DEFAULT_MARK, is_top=False)
hometown["source"] = "bank"
hometown["heat"] = "must"
hometown["questions"] = [
    {"id": "h1", "text": "Where is your hometown?"},
    {"id": "h2", "text": "Please describe your hometown a little."},   # 旧版误并
    {"id": "h3", "text": "Is that a big city or a small place?"},      # 旧版误并续卡小问
]
must_node["children"] = [hometown]
cols = [legacy_node, must_node]

print("\n第一次合并(带旧数据迁移+清洗):", merge(cols, topics))
print("一级列表:", [n["title"] for n in cols])
print("其他主题剩余子节点:", len(legacy_node["children"]))
print("必考话题数(应7):", len(must_node["children"]))
for c in must_node["children"]:
    print("  ", c["title"][:55], "| heat:", c.get("heat"), "| q:", len(c.get("questions") or []))
print("Hometown 残留误并小问:",
      [q["text"] for q in hometown["questions"]])
moved = None
for n in cols:
    if n["title"] == "事物类":
        for c in n["children"]:
            if "包含动物的故事或书" in c["title"]:
                                moved = c
if moved is None:
    # 该话题属于事物类（cat 来自 h4）；找不到则打印各类下匹配
    for n in cols:
        for c in (n.get("children") or []):
            if "动物" in c["title"]:
                print("  找到于:", n["title"], "->", c["title"])
                moved = c
                break
print("迁移后话题标题:", moved["title"] if moved else "未找到")
print("清洗后题目:")
for q in (moved["questions"] if moved else []):
    print("  ", q.get("part") or "--", "|", q["text"][:60], "| hints:", len(q.get("hints") or []))
print("\n第二次合并(应 0/0/0/0):", merge(cols, topics))

# 场景 2：季度更替模拟
topics2 = []
for t in topics:
    t2 = dict(t)
    if t2["heat"] == "hot" and hash(t2["title"]) % 3 == 0:
        topics2.append({**t2, "heat": "keep"})
    elif t2["heat"] == "hot" and hash(t2["title"]) % 3 == 1:
        continue
    else:
        topics2.append(t2)
print("季度更替合并:", merge(cols, topics2))
print("热度分布:", Counter(str(ch.get("heat")) for n in cols for ch in (n.get("children") or [])))
print("再次相同合并(应 0/0/0/0):", merge(cols, topics2))
