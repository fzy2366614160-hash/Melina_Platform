"""听力 RSS 要把音频地址和较长原文留下来。"""

from app.acquisition.contracts import FeedSourceSpec
from app.acquisition.rss_fetcher import _parse_rss_or_atom


def test_audio_enclosure_is_not_treated_as_the_picture():
    xml = """<?xml version="1.0"?>
    <rss><channel><item>
      <title>A short talk</title>
      <link>https://example.com/talk</link>
      <description>Short blurb only.</description>
      <content:encoded xmlns:content="http://purl.org/rss/1.0/modules/content/">
        This is the full transcript. It is much longer than the blurb and should be kept.
      </content:encoded>
      <enclosure url="https://cdn.example.com/talk.mp3" type="audio/mpeg"/>
      <enclosure url="https://cdn.example.com/cover.jpg" type="image/jpeg"/>
    </item></channel></rss>
    """
    source = FeedSourceSpec(id="ted", name="TED", url="https://example.com/feed")
    items = _parse_rss_or_atom(xml, source, 5)
    assert len(items) == 1
    assert items[0].extras.get("audio_url") == "https://cdn.example.com/talk.mp3"
    assert items[0].image_url == "https://cdn.example.com/cover.jpg"
    assert "full transcript" in items[0].body_text
    assert len(items[0].body_text) > len("Short blurb only.")
