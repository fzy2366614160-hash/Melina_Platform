"""Curated default subscriptions — single source for registry seeding."""

from __future__ import annotations

from app.common.acquisition.contracts import FeedSourceSpec

# English 阅读/听力：国内可直连的英文 RSS（category 独立，与 observatory 全球源不冲突）
ENGLISH_LEARNING_SOURCES: tuple[FeedSourceSpec, ...] = (
    FeedSourceSpec(
        id="cgtn_world",
        name="CGTN - World",
        url="https://www.cgtn.com/subscribe/rss/section/world.xml",
        category="english_learning",
        language="en",
    ),
    FeedSourceSpec(
        id="cgtn_china",
        name="CGTN - China",
        url="https://www.cgtn.com/subscribe/rss/section/china.xml",
        category="english_learning",
        language="en",
    ),
    FeedSourceSpec(
        id="sixthtone",
        name="Sixth Tone",
        url="https://www.sixthtone.com/rss",
        category="english_learning",
        language="en",
    ),
    FeedSourceSpec(
        id="nasa",
        name="NASA - Breaking News",
        url="https://www.nasa.gov/rss/dyn/breaking_news.rss",
        category="english_learning",
        language="en",
    ),
    FeedSourceSpec(
        id="npr",
        name="NPR - Top Stories",
        url="https://feeds.npr.org/1001/rss.xml",
        category="english_learning",
        language="en",
    ),
)

# UI 展示用分类（registry 仍用 english_learning 过滤）
WORKSPACE_DISPLAY_CATEGORIES: dict[str, str] = {
    "cgtn_world": "国际新闻",
    "cgtn_china": "国内新闻",
    "sixthtone": "深度报道",
    "nasa": "科技太空",
    "npr": "综合新闻",
}


# 听力素材：各机构公开的节目 RSS。打不开时由页面显示错误，不换成别的新闻源。
LISTENING_SOURCES: tuple[FeedSourceSpec, ...] = (
    FeedSourceSpec(
        id="ted_talks_daily",
        name="TED Talks Daily",
        url="https://feeds.megaphone.fm/TED_TALKS_DAILY",
        category="english_listening",
        language="en",
    ),
    FeedSourceSpec(
        id="voa_learning_english",
        name="VOA Learning English",
        url="https://learningenglish.voanews.com/podcast/?count=20",
        category="english_listening",
        language="en",
    ),
    FeedSourceSpec(
        id="bbc_6_minute",
        name="BBC 6 Minute English",
        url="https://podcasts.files.bbci.co.uk/p02pc9tn.rss",
        category="english_listening",
        language="en",
    ),
)

LISTENING_PUBLISHERS: dict[str, str] = {
    "ted_talks_daily": "TED",
    "voa_learning_english": "美国之音",
    "bbc_6_minute": "BBC",
}


def listening_workspace_sources() -> list[dict]:
    out: list[dict] = []
    for spec in LISTENING_SOURCES:
        out.append(
            {
                "id": spec.id,
                "name": spec.name,
                "url": spec.url,
                "publisher": LISTENING_PUBLISHERS.get(spec.id, spec.name),
                "category": spec.category,
                "enabled": True,
            }
        )
    return out


def workspace_category_for(spec: FeedSourceSpec) -> str:
    return WORKSPACE_DISPLAY_CATEGORIES.get(spec.id, spec.category)


def english_learning_workspace_sources() -> list[dict]:
    """Legacy workspace ``reading.news_sources`` shape."""
    out: list[dict] = []
    for spec in ENGLISH_LEARNING_SOURCES:
        out.append(
            {
                "id": spec.id,
                "name": spec.name,
                "url": spec.url,
                "category": workspace_category_for(spec),
                "enabled": spec.enabled,
            }
        )
    return out
