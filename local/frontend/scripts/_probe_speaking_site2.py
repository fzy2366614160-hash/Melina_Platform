# -*- coding: utf-8 -*-
import re
import urllib.request

url = "https://shishiapcs.github.io/esl-speaking-ielts-topics-updating/"
req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
html = urllib.request.urlopen(req, timeout=30).read().decode("utf-8")

# 锚点 id 形如 sec-1-p1-1 / sec-1-c-2-t-3
ids = re.findall(r'id="(sec-[^"]+)"', html)
print("sec- ids:", len(ids))
for i in ids[:40]:
    print("  ", i)

# 找到第一个 Part 1 话题段落的原始 HTML 片段（从 h3 Part 1 起 2500 字符）
m = re.search(r"<h3[^>]*>Part 1</h3>", html)
if m:
    print("=== Part 1 raw snippet ===")
    print(html[m.start():m.start() + 2500])
