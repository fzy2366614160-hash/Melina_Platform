# -*- coding: utf-8 -*-
import json
import sys
import urllib.request

sys.path.insert(0, r"e:/Python/pythonProjectAI/LLM/pyside")
from app.apps.english_learning import model as elm

_MARK = " (Default)"
req = urllib.request.Request(
    "https://yanyihann.github.io/ielts-site/data.json",
    headers={"User-Agent": "Mozilla/5.0"},
)
data = json.loads(urllib.request.urlopen(req, timeout=30).read().decode("utf-8"))


def merge(cols, data):
    tops = {str(n.get("title", "")): n for n in cols if isinstance(n, dict)}
    aq = sk = nt = 0
    for item in data:
        if not isinstance(item, dict):
            continue
        topic = str(item.get("topic") or "Other").strip() or "Other"
        en = " ".join(str(item.get("en") or "").split())
        if not en:
            continue
        top = tops.get(topic)
        if top is None:
            top = {"id": elm.new_id("cn"), "title": topic, "category": "Default Bank",
                   "body": "", "blocks": [], "children": []}
            cols.append(top)
            tops[topic] = top
            nt += 1
        children = top.setdefault("children", [])
        existing = {str(c.get("title", "")).replace(_MARK, "").strip()
                    for c in children if isinstance(c, dict)}
        if en in existing:
            sk += 1
            continue
        children.append({"id": elm.new_id("cc"), "title": en + _MARK,
                         "body": "", "blocks": []})
        aq += 1
    return nt, aq, sk


manual_q = ("Some people think family has great influence on children's development. "
            "Others, however, believe that other things, such as media, have greater effects. "
            "Discuss both these views and give your own opinion.")
cols = [
    {"id": "cn_x", "title": "Society & Family", "category": "其他", "body": "", "blocks": [],
     "children": [{"id": "cc_1", "title": manual_q, "body": "", "blocks": []}]},
    {"id": "cn_y", "title": "My Manual Topic", "category": "其他", "body": "", "blocks": [],
     "children": []},
]
print("第一次导入 (新增一级/新增题/跳过):", merge(cols, data))
print("第二次导入 (应 0/0/601 跳过):", merge(cols, data))
print("一级分类:", [n["title"] for n in cols])
print("手动目录保留:", cols[1]["title"])
print("手动题目未被加后缀:", cols[0]["children"][0]["title"] == manual_q)
print("示例新题:", cols[0]["children"][1]["title"][:100])
print("Society & Family 题数(手动1+默认):", len(cols[0]["children"]))
print("总题数:", sum(len(n["children"]) for n in cols))
