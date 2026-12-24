# -*- coding: utf-8 -*-
import re
import urllib.request

url = "https://shishiapcs.github.io/esl-speaking-ielts-topics-updating/"
req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
html = urllib.request.urlopen(req, timeout=30).read().decode("utf-8")

# 所有 details 的 class 与 id
print("=== details 标签类型 ===")
from collections import Counter
cls = Counter(re.findall(r'<details class="([^"]+)"', html))
print(cls)

# h2 一、新题 之后、第一个 topic-card 之前的 HTML
m = re.search(r"<h2>一、新题.*?</h2>", html)
if m:
    print("\n=== h2 之后 500 字符 ===")
    print(html[m.end():m.end() + 500])

# Part 2 & Part 3 h3 之后的 HTML
m2 = re.search(r"<h3>Part 2 &amp; Part 3</h3>", html)
if m2:
    print("\n=== Part2&3 h3 之后 600 字符 ===")
    print(html[m2.end():m2.end() + 600])

# sec-3-d-2 Hometown 区域
m3 = re.search(r'<details class="topic-card" id="sec-3-d-2"[^>]*>', html)
if m3:
    print("\n=== 必考 Hometown 之后 900 字符 ===")
    print(html[m3.start():m3.start() + 900])
