# -*- coding: utf-8 -*-
import re
import urllib.request

url = "https://shishiapcs.github.io/esl-speaking-ielts-topics-updating/"
req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
html = urllib.request.urlopen(req, timeout=30).read().decode("utf-8")

# 必考区：sec-3 起的 2000 字符
m = re.search(r'<h2[^>]*>三、必考题</h2>', html)
if m:
    print("=== 必考题 raw ===")
    print(html[m.start():m.start() + 2200])

# Part2&3 第一个话题卡：sec-1-c-1-t-1
m2 = re.search(r'<details class="topic-card" id="sec-1-c-1-t-1">', html)
if m2:
    print("\n=== Part2&3 话题卡 raw ===")
    print(html[m2.start():m2.start() + 1800])
