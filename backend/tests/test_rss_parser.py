"""Tests for RSS/Atom feed parsing — the foundation of the entire scraper.

Every article in the system originates from feed parsing.  Bugs here
cause data loss (missed articles), data corruption (wrong dates/categories),
or pollution (media files indexed as articles).
"""

from datetime import datetime, timezone

from app.scraper.rss_parser import (
    parse_rss_date,
    _is_media_url,
    _xml_text,
    _parse_feed_xml,
)
import xml.etree.ElementTree as ET


# ═══════════════════════════════════════════════════════════════════════
# Date parsing — must handle every format seen in real Croatian RSS feeds
# ═══════════════════════════════════════════════════════════════════════


class TestParseDateShould:

    def test_should_parse_rfc2822_date(self):
        result = parse_rss_date("Mon, 15 Jan 2024 10:30:00 +0100")
        assert result is not None
        assert result.year == 2024 and result.month == 1 and result.day == 15

    def test_should_parse_iso8601_with_offset(self):
        result = parse_rss_date("2024-01-15T10:30:00+01:00")
        assert result is not None
        assert result.year == 2024

    def test_should_parse_iso8601_with_z_suffix(self):
        result = parse_rss_date("2024-01-15T10:30:00Z")
        assert result is not None
        assert result.tzinfo is not None

    def test_should_parse_iso8601_with_milliseconds(self):
        result = parse_rss_date("2024-01-15T10:30:00.123+00:00")
        assert result is not None
        assert result.year == 2024

    def test_should_parse_iso8601_without_timezone(self):
        result = parse_rss_date("2024-01-15T10:30:00")
        assert result is not None
        assert result.hour == 10 and result.minute == 30

    def test_should_parse_space_separated_datetime(self):
        result = parse_rss_date("2024-01-15 10:30:00")
        assert result is not None
        assert result.day == 15

    def test_should_return_none_for_empty_string(self):
        assert parse_rss_date("") is None

    def test_should_return_none_for_unparseable_garbage(self):
        assert parse_rss_date("not-a-date-at-all") is None

    def test_should_strip_whitespace_before_parsing(self):
        result = parse_rss_date("  2024-01-15T10:30:00  ")
        assert result is not None


# ═══════════════════════════════════════════════════════════════════════
# Media URL detection — prevents binary files from being indexed
# ═══════════════════════════════════════════════════════════════════════


class TestMediaUrlDetectionShould:

    def test_should_detect_video_urls(self):
        assert _is_media_url("https://cdn.example.com/clip.mp4") is True
        assert _is_media_url("https://cdn.example.com/clip.avi") is True
        assert _is_media_url("https://cdn.example.com/clip.mov") is True

    def test_should_detect_audio_urls(self):
        assert _is_media_url("https://cdn.example.com/song.mp3") is True
        assert _is_media_url("https://cdn.example.com/song.wav") is True

    def test_should_detect_image_and_document_urls(self):
        assert _is_media_url("https://cdn.example.com/photo.jpg") is True
        assert _is_media_url("https://cdn.example.com/photo.png") is True
        assert _is_media_url("https://cdn.example.com/doc.pdf") is True

    def test_should_not_flag_regular_article_urls(self):
        assert _is_media_url("https://news.hr/vijesti/article-123") is False
        assert _is_media_url("https://news.hr/sport/2024/game-recap") is False

    def test_should_not_flag_urls_without_extension(self):
        assert _is_media_url("https://news.hr/latest") is False

    def test_should_ignore_query_params_after_media_extension(self):
        assert _is_media_url("https://cdn.hr/video.mp4?quality=hd") is True


# ═══════════════════════════════════════════════════════════════════════
# XML text extraction helper
# ═══════════════════════════════════════════════════════════════════════


class TestXmlTextShould:

    def test_should_extract_text_content(self):
        root = ET.fromstring("<root><title>Breaking News</title></root>")
        assert _xml_text(root, "title") == "Breaking News"

    def test_should_return_empty_string_for_missing_element(self):
        root = ET.fromstring("<root><other>x</other></root>")
        assert _xml_text(root, "title") == ""

    def test_should_return_empty_string_for_self_closing_element(self):
        root = ET.fromstring("<root><title/></root>")
        assert _xml_text(root, "title") == ""


# ═══════════════════════════════════════════════════════════════════════
# Full feed XML parsing — the core RSS→article transformation
# ═══════════════════════════════════════════════════════════════════════


class TestParseFeedXmlShould:

    def test_should_parse_rss20_feed_with_all_fields(self):
        xml = b"""<?xml version="1.0"?>
        <rss version="2.0"><channel>
          <item>
            <title>Croatia wins match</title>
            <link>https://news.hr/sport/croatia-wins</link>
            <pubDate>Mon, 15 Jan 2024 10:30:00 +0000</pubDate>
            <category>Sport</category>
            <description>A great victory</description>
          </item>
        </channel></rss>"""

        articles = _parse_feed_xml(xml)

        assert len(articles) == 1
        assert articles[0]["title"] == "Croatia wins match"
        assert articles[0]["url"] == "https://news.hr/sport/croatia-wins"
        assert articles[0]["category"] == "Sport"
        assert articles[0]["summary"] == "A great victory"
        assert articles[0]["published"] is not None

    def test_should_parse_atom_feed_correctly(self):
        xml = b"""<?xml version="1.0"?>
        <feed xmlns="http://www.w3.org/2005/Atom">
          <entry>
            <title>Atom Article</title>
            <link href="https://news.hr/atom-1" />
            <updated>2024-01-15T10:30:00Z</updated>
            <summary>Summary text</summary>
          </entry>
        </feed>"""

        articles = _parse_feed_xml(xml)

        assert len(articles) == 1
        assert articles[0]["title"] == "Atom Article"
        assert articles[0]["url"] == "https://news.hr/atom-1"

    def test_should_parse_multiple_items_in_feed(self):
        xml = b"""<?xml version="1.0"?>
        <rss version="2.0"><channel>
          <item>
            <title>First</title>
            <link>https://news.hr/1</link>
          </item>
          <item>
            <title>Second</title>
            <link>https://news.hr/2</link>
          </item>
          <item>
            <title>Third</title>
            <link>https://news.hr/3</link>
          </item>
        </channel></rss>"""

        articles = _parse_feed_xml(xml)
        assert len(articles) == 3

    def test_should_filter_articles_older_than_since_date(self):
        xml = b"""<?xml version="1.0"?>
        <rss version="2.0"><channel>
          <item>
            <title>Old Article</title>
            <link>https://news.hr/old</link>
            <pubDate>Mon, 01 Jan 2024 00:00:00 +0000</pubDate>
          </item>
          <item>
            <title>New Article</title>
            <link>https://news.hr/new</link>
            <pubDate>Mon, 20 Jan 2024 12:00:00 +0000</pubDate>
          </item>
        </channel></rss>"""

        since = datetime(2024, 1, 10, tzinfo=timezone.utc)
        articles = _parse_feed_xml(xml, since=since)

        assert len(articles) == 1
        assert articles[0]["title"] == "New Article"

    def test_should_include_articles_without_date_when_since_is_set(self):
        """Articles with no pubDate should still be included — better safe than sorry."""
        xml = b"""<?xml version="1.0"?>
        <rss version="2.0"><channel>
          <item>
            <title>No Date Article</title>
            <link>https://news.hr/no-date</link>
          </item>
        </channel></rss>"""

        since = datetime(2024, 1, 10, tzinfo=timezone.utc)
        articles = _parse_feed_xml(xml, since=since)

        assert len(articles) == 1

    def test_should_skip_media_links_in_feed(self):
        xml = b"""<?xml version="1.0"?>
        <rss version="2.0"><channel>
          <item>
            <title>Video Post</title>
            <link>https://cdn.hr/video.mp4</link>
          </item>
          <item>
            <title>Real Article</title>
            <link>https://news.hr/real-article</link>
          </item>
        </channel></rss>"""

        articles = _parse_feed_xml(xml)

        assert len(articles) == 1
        assert articles[0]["title"] == "Real Article"

    def test_should_return_empty_list_for_malformed_xml(self):
        articles = _parse_feed_xml(b"<<<this is not xml at all>>>")
        assert articles == []

    def test_should_strip_html_tags_from_description(self):
        xml = b"""<?xml version="1.0"?>
        <rss version="2.0"><channel>
          <item>
            <title>Article</title>
            <link>https://news.hr/a</link>
            <description>&lt;p&gt;Hello &lt;b&gt;world&lt;/b&gt;&lt;/p&gt;</description>
          </item>
        </channel></rss>"""

        articles = _parse_feed_xml(xml)

        assert len(articles) == 1
        assert "<" not in articles[0]["summary"]
        assert "Hello" in articles[0]["summary"]

    def test_should_strip_cdata_wrapper_from_description(self):
        xml = b"""<?xml version="1.0"?>
        <rss version="2.0"><channel>
          <item>
            <title>Article</title>
            <link>https://news.hr/a</link>
            <description><![CDATA[<p>CDATA content</p>]]></description>
          </item>
        </channel></rss>"""

        articles = _parse_feed_xml(xml)

        assert len(articles) == 1
        assert "CDATA content" in articles[0]["summary"]

    def test_should_extract_category_from_url_path_when_tag_missing(self):
        xml = b"""<?xml version="1.0"?>
        <rss version="2.0"><channel>
          <item>
            <title>Sport Article</title>
            <link>https://news.hr/sport/2024/big-game</link>
          </item>
        </channel></rss>"""

        articles = _parse_feed_xml(xml)

        assert len(articles) == 1
        assert articles[0]["category"] == "Sport"

    def test_should_not_use_numeric_path_segment_as_category(self):
        xml = b"""<?xml version="1.0"?>
        <rss version="2.0"><channel>
          <item>
            <title>Article</title>
            <link>https://news.hr/12345/article</link>
          </item>
        </channel></rss>"""

        articles = _parse_feed_xml(xml)

        assert len(articles) == 1
        assert articles[0]["category"] != "12345"

    def test_should_truncate_summary_to_300_characters(self):
        long_desc = "A" * 500
        xml = f"""<?xml version="1.0"?>
        <rss version="2.0"><channel>
          <item>
            <title>Long Article</title>
            <link>https://news.hr/long</link>
            <description>{long_desc}</description>
          </item>
        </channel></rss>""".encode()

        articles = _parse_feed_xml(xml)

        assert len(articles[0]["summary"]) <= 300

    def test_should_require_both_title_and_link(self):
        xml = b"""<?xml version="1.0"?>
        <rss version="2.0"><channel>
          <item><title>Title Only</title></item>
          <item><link>https://news.hr/link-only</link></item>
        </channel></rss>"""

        articles = _parse_feed_xml(xml)
        assert len(articles) == 0

    def test_should_strip_whitespace_from_title_and_url(self):
        xml = b"""<?xml version="1.0"?>
        <rss version="2.0"><channel>
          <item>
            <title>  Padded Title  </title>
            <link>  https://news.hr/padded  </link>
          </item>
        </channel></rss>"""

        articles = _parse_feed_xml(xml)

        assert articles[0]["title"] == "Padded Title"
        assert articles[0]["url"] == "https://news.hr/padded"
