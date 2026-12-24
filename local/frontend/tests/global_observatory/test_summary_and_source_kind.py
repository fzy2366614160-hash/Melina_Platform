import os
import sys

PYSIDE = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if PYSIDE not in sys.path:
    sys.path.insert(0, PYSIDE)

from app.apps.global_observatory.display import EMPTY_SUMMARY_SECTION, format_desktop_summary
from app.apps.global_observatory.subscriptions import normalize_subscription, validate_subscription_url


def test_desktop_summary_keeps_requested_order_and_empty_sections():
    payload = {
        "sections": [
            {"name": "小科技（订阅、开源项目、测评）", "text": "- 开源项目（示例）"},
            {"name": "政治", "text": "- 议会法案（示例）"},
            {"name": "经济金融", "text": ""},
            {"name": "科技", "text": "这一节暂无近几天的新闻。"},
        ]
    }
    text = format_desktop_summary(payload)
    positions = [text.index(title) for title in ("政治", "经济金融", "科技", "其他", "小科技")]
    assert positions == sorted(positions)
    assert "议会法案" in text
    assert "开源项目" in text
    assert text.count(EMPTY_SUMMARY_SECTION) >= 2


def test_source_kind_survives_normalize_and_rejects_login_or_non_feed():
    row = normalize_subscription(
        {
            "name": "示例测评",
            "url": "https://example.com/reviews.xml",
            "source_kind": "review",
        }
    )
    assert row["source_kind"] == "review"
    assert validate_subscription_url("https://github.com/login", "github")
    assert validate_subscription_url("https://github.com/example/repo", "github")
    assert validate_subscription_url("https://example.com/feed.xml", "github") == ""
    assert validate_subscription_url("https://example.com/news", "wechat")
