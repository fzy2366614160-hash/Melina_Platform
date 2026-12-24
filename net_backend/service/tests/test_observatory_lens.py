import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "shared")))

from observatory_lens import (  # noqa: E402
    WORLD_LENS_ID,
    LensImportError,
    admission,
    apply_fetch_result,
    circuit_open,
    default_document,
    guess_category_id,
    load_lenses,
    merge_import,
    twin_lens,
    validate_import,
)


def test_default_document_keeps_world_and_uncategorized():
    doc = default_document()
    assert doc["active_lens_id"] == WORLD_LENS_ID
    ids = {lens["id"] for lens in doc["lenses"]}
    assert "world-news" in ids
    assert "3d-twin" in ids
    world = next(lens for lens in doc["lenses"] if lens["id"] == "world-news")
    assert world["legacy_classifier"] is True
    assert any(node["id"] == "uncategorized" and node["system"] for node in world["categories"])


def test_admission_legacy_keeps_items_and_keyword_lens_filters():
    world = next(lens for lens in default_document()["lenses"] if lens["id"] == "world-news")
    ok, hits = admission("娱乐新闻", "明星", world, "keyword")
    assert ok is True
    assert hits == []

    twin = twin_lens()
    ok, hits = admission("A note on Gaussian Splatting", "demo", twin, "keyword")
    assert ok is True
    assert "Gaussian Splatting" in hits
    dropped, _ = admission("Quarterly earnings", "revenue only", twin, "keyword")
    assert dropped is False
    kept, hits = admission("Quarterly earnings", "revenue only", twin, "all")
    assert kept is True
    assert hits == []
    blocked, _ = admission("高斯泼溅娱乐", "明星八卦", {**twin, "exclude_keywords": ["八卦"]}, "all")
    assert blocked is False


def test_guess_category_falls_back_to_uncategorized():
    twin = twin_lens()
    assert guess_category_id("城市数字孪生方案", "", twin) == "twin"
    assert guess_category_id("unrelated market note", "", twin) == "uncategorized"


def test_circuit_opens_for_four_intervals_then_retries():
    sub = {"fail_streak": 0, "fetch_interval_minutes": 30}
    start = datetime(2026, 1, 1, 12, 0, 0)
    for _ in range(3):
        apply_fetch_result(sub, False, "timeout", start.isoformat())
    assert sub["fail_streak"] == 3
    assert circuit_open(sub, start + timedelta(minutes=1)) is True
    assert circuit_open(sub, start + timedelta(minutes=121)) is False
    apply_fetch_result(sub, True, "", (start + timedelta(hours=3)).isoformat())
    assert sub["fail_streak"] == 0
    assert circuit_open(sub, start + timedelta(hours=3)) is False


def test_import_rejects_duplicate_category_and_copies_sources(tmp_path):
    doc = default_document()
    subs = [
        {"id": "keep", "name": "BBC", "url": "https://example.com/bbc", "lens_id": "world-news", "enabled": True}
    ]
    bad = {
        "kind": "observatory_lens",
        "lens": {
            "id": "custom",
            "name": "自定义",
            "categories": [
                {"id": "a", "name": "甲"},
                {"id": "a", "name": "乙"},
            ],
        },
        "subscriptions": [{"name": "x", "url": "https://example.com/a", "layer_id": "academic"}],
    }
    assert any("重复" in err for err in validate_import(bad))
    try:
        merge_import(doc, subs, bad)
        raise AssertionError("expected import error")
    except LensImportError as exc:
        assert exc.errors

        payload = {
            "kind": "observatory_lens",
            "lens": {"id": "custom", "name": "自定义", "keywords": ["NeRF"], "categories": [{"id": "a", "name": "甲"}]},
            "subscriptions": [
                {"id": "old", "name": "论文", "url": "https://example.com/a", "layer_id": "academic", "admit": "keyword"},
            ],
        }
        merged, new_subs, report = merge_import(doc, list(subs), payload)
        assert report["added"] == 1
        assert report["skipped"] == 0
        again = {
            "kind": "observatory_lens",
            "lens": {"id": "custom", "name": "自定义", "categories": [{"id": "a", "name": "甲"}]},
            "subscriptions": [
                {"name": "再导入", "url": "https://example.com/a", "layer_id": "academic"},
            ],
        }
        _merged2, _subs2, report2 = merge_import(merged, new_subs, again)
        assert report2["added"] == 0
        assert report2["skipped"] == 1
    assert any(sub["id"] == "keep" for sub in new_subs)
    copied = [sub for sub in new_subs if sub.get("lens_id") == "custom"]
    assert len(copied) == 1
    assert copied[0]["id"] != "old"
    assert any(node["id"] == "uncategorized" for node in next(l for l in merged["lenses"] if l["id"] == "custom")["categories"])
    path = tmp_path / "lenses.json"
    load_lenses(str(path))
    assert not path.exists()
