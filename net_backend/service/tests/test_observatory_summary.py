import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.observatory.summary import EMPTY_SECTION, SECTION_ORDER, build_recent_summary


def test_summary_keeps_section_order_and_marks_empty_sections():
    now = datetime(2026, 12, 24, 10, 0, 0)
    items = [
        {
            "title": "议会通过新法案",
            "summary": "议会表决通过。",
            "source": "示例政治",
            "category_id": "g_politics",
            "published_at": "2026-12-23T08:00:00",
        },
        {
            "title": "开源项目发布新版本",
            "summary": "维护者发布了版本说明。",
            "source": "示例开源",
            "source_kind": "github",
            "published_at": "2026-12-22T08:00:00",
        },
        {
            "title": "过期新闻",
            "summary": "不应进入近几天总结。",
            "source": "旧闻",
            "category_id": "g_politics",
            "published_at": "2026-11-01T08:00:00",
        },
    ]
    result = build_recent_summary(items, now=now)
    assert [section["name"] for section in result["sections"]] == list(SECTION_ORDER)
    by_name = {section["name"]: section for section in result["sections"]}
    assert by_name["政治"]["items"][0]["title"] == "议会通过新法案"
    assert by_name["小科技（订阅、开源项目、测评）"]["items"][0]["title"] == "开源项目发布新版本"
    assert by_name["经济金融"]["text"] == EMPTY_SECTION
    assert by_name["科技"]["text"] == EMPTY_SECTION
    assert by_name["其他（环境、冲突、战争）"]["text"] == EMPTY_SECTION
    assert "过期新闻" not in result["text"]
