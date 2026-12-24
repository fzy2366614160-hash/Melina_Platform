"""有道结果页：播放器文案不能进释义，词典书名不能进例句。"""

from app.english_crawler.sources.youdao_adapter import YoudaoAdapter


_HTML = """
<html><body>
<div class="per-phone">英 / əˈbɒlɪʃ /</div>
<div class="per-phone">/ əˈbɒlɪʃ /</div>
<div class="per-phone">美 / əˈbɑːlɪʃ /</div>
<div class="basic"><p class="word-exp">v. 废除，废止，取消</p></div>
<div id="phrsListTab"><div class="trans-container"><ul>
<li>语速 0.5x 1.0X 1.5X</li>
<li>发音 英式发音 美式发音</li>
<li>第三人称单数 abolishes</li>
<li>现在分词 abolishing</li>
</ul></div></div>
<div class="blng_sents_part"><ul><li>
<p class="sen-eng">These reforms will abolish racially discriminatory laws.</p>
<p class="sen-ch">这些改革将废除种族歧视法律。</p>
<p class="secondary">《柯林斯英汉双解大词典》</p>
</li></ul></div>
</body></html>
"""


def test_json_headword_strips_example_prefix():
    from app.english_crawler.sources.youdao_adapter import _json_headword

    assert _json_headword({"input": "lj:striking"}) == "striking"
    assert _json_headword({"input": "z"}) == "z"
    assert _json_headword({"input": "F"}) == "F"


def test_jsonapi_keeps_three_homepage_examples():
    payload = {
        "ec": {"word": [{"usphone": "ʃeɪv", "ukphone": "ʃeɪv", "trs": [
            {"tr": [{"l": {"i": ["v. 剃（须），刮去（毛发）"]}}]}
        ]}]},
        "blng_sents": {"sentence-pair": [
            {"sentence": "He shaved his beard.", "sentence-translation": "他刮了胡子。"},
            {"sentence": "She shaved the cheese.", "sentence-translation": "她把奶酪削成薄片。"},
            {"sentence": "We shaved ten seconds off.", "sentence-translation": "我们缩短了十秒。"},
            {"sentence": "This fourth sentence should wait.", "sentence-translation": "第四句先不放。"},
        ]},
    }
    entry = YoudaoAdapter()._entry_from_jsonapi("shave", payload)
    assert entry is not None
    assert len(entry["examples"]) == 3
    assert entry["examples"][0]["zh"] == "他刮了胡子。"
    assert "剃" in entry["meanings"][0]["definition"]


def test_jsonapi_reads_homepage_example_block():
    payload = {
        "ec": {"word": [{"usphone": "v", "ukphone": "v", "trs": [
            {"tr": [{"l": {"i": ["n. 脊椎动物"]}}]}
        ]}]},
        "blng_sents_part": {"sentence-pair": [
            {"sentence": "Most vertebrate brains are split.", "sentence-translation": "大多数脊椎动物的脑是分开的。"},
            {"sentence": "Fish are vertebrate animals.", "sentence-translation": "鱼是脊椎动物。"},
            {"sentence": "A vertebrate has a backbone.", "sentence-translation": "脊椎动物有脊柱。"},
            {"sentence": "This fourth sentence should wait.", "sentence-translation": "第四句先不放。"},
        ]},
    }
    entry = YoudaoAdapter()._entry_from_jsonapi("vertebrate", payload)
    assert entry is not None
    assert len(entry["examples"]) == 3
    assert "脊椎" in entry["examples"][0]["zh"]


def test_youdao_html_drops_player_chrome_and_book_title():
    parsed = YoudaoAdapter()._parse_html("abolish", _HTML)
    assert parsed is not None
    defs = [m["definition"] for m in parsed["meanings"]]
    blob = " ".join(defs)
    assert "语速" not in blob
    assert "英式发音" not in blob
    assert any("废除" in d for d in defs)
    labels = [f["label"] for f in parsed["forms"]]
    assert "第三人称单数" in labels
    assert "现在分词" in labels
    examples = parsed["examples"]
    assert examples
    assert examples[0]["en"].startswith("These reforms")
    assert all("柯林斯" not in e["en"] for e in examples)
    assert parsed["phonetic_uk"] == "/əˈbɒlɪʃ/"
    assert parsed["phonetic_us"] == "/əˈbɑːlɪʃ/"


def test_nuxt_examples_cap_at_ten():
    chunks = []
    for i in range(12):
        chunks.append(
            'sentence:"This example sentence number %d is long enough to keep."'
            ',sentence-translation:"例句%d"' % (i, i)
        )
    got = YoudaoAdapter._examples_from_nuxt("\n".join(chunks))
    assert len(got) == 10
    assert got[0]["en"].startswith("This example sentence number 0")
    assert got[0]["zh"] == "例句0"


def test_highlight_spaces_do_not_duplicate_examples():
    from app.english_crawler.sources.youdao_adapter import clean_example_en

    assert clean_example_en("a dependable companion .") == "a dependable companion."
    assert clean_example_en("50 five- acre parcels") == "50 five-acre parcels"
    html = """
    <div class="blng_sents_part"><ul>
    <li><p class="sen-eng">He was a good friend, a dependable companion .</p>
        <p class="sen-ch">他是可靠的同伴。</p></li>
    <li><p class="sen-eng">He was a good friend, a dependable companion.</p>
        <p class="sen-ch">他是可靠的同伴。</p></li>
    <li><p class="sen-eng">50 five- acre parcels have already been sold.</p>
        <p class="sen-ch">五十块地已经卖掉了。</p></li>
    </ul></div>
    """
    from bs4 import BeautifulSoup
    got = YoudaoAdapter._collect_examples(BeautifulSoup(html, "html.parser"))
    assert [e["en"] for e in got] == [
        "He was a good friend, a dependable companion.",
        "50 five-acre parcels have already been sold.",
    ]
