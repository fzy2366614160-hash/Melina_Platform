# -*- coding: utf-8 -*-
import re
import urllib.request

url = "https://shishiapcs.github.io/esl-speaking-ielts-topics-updating/"
req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
html = urllib.request.urlopen(req, timeout=30).read().decode("utf-8")
print("HTML size:", len(html))

for tag in ("h1", "h2", "h3", "h4", "h5"):
    hs = re.findall(r"<%s[^>]*>(.*?)</%s>" % (tag, tag), html, re.S)
    print(tag, "count:", len(hs))


def clean(s):
    return re.sub(r"<[^>]+>", "", s).strip()[:70]


for tag in ("h2", "h3", "h4"):
    hs = re.findall(r"<%s[^>]*>(.*?)</%s>" % (tag, tag), html, re.S)
    print("---", tag, "first 40 ---")
    for h in hs[:40]:
        print("  ", clean(h))
