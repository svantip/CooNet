"""Tests for RSS feed validation — determines whether a URL is a valid feed.

Feed discovery is the first step when adding a new portal.  If validation
is wrong, portals either fail to register (false negative) or register with
a non-feed URL (false positive), causing all scraping for that portal to break.
"""

from app.scraper.feed_discovery import _is_valid_rss


class TestIsValidRssShould:

    def test_should_recognize_rss20_feed(self):
        content = '<?xml version="1.0"?><rss version="2.0"><channel></channel></rss>'
        assert _is_valid_rss(content) is True

    def test_should_recognize_atom_feed(self):
        content = '<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"></feed>'
        assert _is_valid_rss(content) is True

    def test_should_recognize_feed_with_atom_tag(self):
        content = '<atom version="1.0"><entry></entry></atom>'
        assert _is_valid_rss(content) is True

    def test_should_reject_regular_html_page(self):
        content = "<html><head><title>News</title></head><body>Hello</body></html>"
        assert _is_valid_rss(content) is False

    def test_should_reject_empty_string(self):
        assert _is_valid_rss("") is False

    def test_should_reject_whitespace_only(self):
        assert _is_valid_rss("   \n  \t  ") is False

    def test_should_reject_json_response(self):
        content = '{"articles": [{"title": "test"}]}'
        assert _is_valid_rss(content) is False

    def test_should_not_detect_rss_tag_beyond_first_500_chars(self):
        padding = "x" * 501
        content = padding + "<rss><channel></channel></rss>"
        assert _is_valid_rss(content) is False

    def test_should_detect_rss_tag_near_start_of_document(self):
        content = '<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel></channel></rss>'
        assert _is_valid_rss(content) is True
