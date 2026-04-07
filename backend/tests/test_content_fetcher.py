"""Tests for article content extraction, cleaning, and validation.

Covers:
  - Junk pattern removal (per-portal boilerplate)
  - Word concatenation fix (trafilatura HTML join bug)
  - Content quality validation (reject non-article stubs)
  - Meta-refresh redirect detection
"""

import pytest

from app.scraper.content_fetcher import (
    clean_article_text,
    is_valid_article_content,
    _fix_missing_spaces,
    _META_REFRESH_RE,
)


# ═══════════════════════════════════════════════════════════════════════
# Junk pattern removal
# ═══════════════════════════════════════════════════════════════════════


class TestCleanArticleText:

    def test_removes_24sata_topic_follow_cta(self):
        text = "Članak.\nOdaberi temu koju želiš pratiti\nPrimaj sve nove vijesti o temi i budi u tijeku"
        assert clean_article_text(text) == "Članak."

    def test_removes_24sata_reading_time(self):
        text = "Naslov\nČitanje članka:\n< 1\nmin\nPravi članak tekst ovdje."
        result = clean_article_text(text)
        assert "Čitanje članka" not in result
        assert "Pravi članak tekst ovdje." in result

    def test_removes_24sata_plus_marker(self):
        text = "Naslov\nPLUS+\nDrugi naslov\nČlanak."
        result = clean_article_text(text)
        assert "PLUS+" not in result
        assert "Članak." in result

    def test_removes_dnevnik_sidebar_footer(self):
        text = "Članak sadržaj.\ntri vijesti o kojima se priča KOLATERALNA ŽRTVA junk"
        assert clean_article_text(text) == "Članak sadržaj."

    def test_removes_dnevnik_notification_toggle(self):
        text = "Članak sadržaj.\nObavijesti uključene\nJunk sidebar text"
        assert clean_article_text(text) == "Članak sadržaj."

    def test_removes_net_hr_comment_policy(self):
        text = "Članak sadržaj.\nKomentiranje na Net.hr dozvoljeno je samo registriranim korisnicima. Bla bla."
        assert clean_article_text(text) == "Članak sadržaj."

    def test_removes_oglas_markers(self):
        text = "Prije.\nOglas\nPoslije."
        result = clean_article_text(text)
        assert "Oglas" not in result
        assert "Prije." in result and "Poslije." in result

    def test_removes_comment_section_cta(self):
        text = "Članak.\nKakvo je tvoje mišljenje o ovome?\nNeki tekst."
        result = clean_article_text(text)
        assert "mišljenje" not in result

    def test_removes_najcitanije_footer(self):
        text = "Članak sadržaj.\nNajčitanije\nJunk 1\nJunk 2"
        assert clean_article_text(text) == "Članak sadržaj."

    def test_removes_video_prompt(self):
        text = "Članak.\nPOGLEDAJTE VIDEO: Nešto nešto\nNastavak."
        result = clean_article_text(text)
        assert "POGLEDAJTE VIDEO" not in result

    def test_removes_sponsored_label(self):
        text = "Članak.\nSPONZORIRANI SADRŽAJ\nNastavak."
        result = clean_article_text(text)
        assert "SPONZORIRANI" not in result

    def test_collapses_excess_newlines(self):
        text = "Paragraf 1.\n\n\n\n\nParagraf 2."
        assert clean_article_text(text) == "Paragraf 1.\n\nParagraf 2."

    def test_preserves_clean_article(self):
        text = "Ovo je članak koji nema nikakav junk.\n\nDrugi paragraf s informacijama."
        assert clean_article_text(text) == text


# ═══════════════════════════════════════════════════════════════════════
# Word concatenation fix
# ═══════════════════════════════════════════════════════════════════════


class TestFixMissingSpaces:

    def test_splits_concatenated_words(self):
        assert _fix_missing_spaces("AtlantikaNa vlasti") == "Atlantika Na vlasti"

    def test_splits_multiple_concatenations(self):
        assert _fix_missing_spaces("u tijekuRat na Bliskom istoku") == "u tijeku Rat na Bliskom istoku"

    def test_preserves_spacex(self):
        assert _fix_missing_spaces("SpaceX lansirao raketu") == "SpaceX lansirao raketu"

    def test_preserves_whatsapp(self):
        assert _fix_missing_spaces("WhatsAppu poruke") == "WhatsAppu poruke"

    def test_preserves_youtube(self):
        assert _fix_missing_spaces("YouTubeu video") == "YouTubeu video"

    def test_preserves_mclaren(self):
        assert _fix_missing_spaces("McLaren pobijedio") == "McLaren pobijedio"

    def test_preserves_lebron(self):
        assert _fix_missing_spaces("LeBron James igra") == "LeBron James igra"

    def test_preserves_gofundme(self):
        assert _fix_missing_spaces("GoFundMe stranica") == "GoFundMe stranica"

    def test_preserves_huffpost(self):
        assert _fix_missing_spaces("HuffPost objavio") == "HuffPost objavio"

    def test_preserves_mcdonald(self):
        assert _fix_missing_spaces("McDonald's restoran") == "McDonald's restoran"

    def test_splits_foto_attribution(self):
        assert _fix_missing_spaces("eFoto MARIO") == "e Foto MARIO"

    def test_splits_vise_reuters(self):
        assert _fix_missing_spaces("VišeREUTERS") == "Više REUTERS"

    def test_no_change_for_normal_text(self):
        text = "Ovo je normalan tekst bez concatenacije."
        assert _fix_missing_spaces(text) == text


# ═══════════════════════════════════════════════════════════════════════
# Content quality validation
# ═══════════════════════════════════════════════════════════════════════


class TestIsValidArticleContent:
    """Validates that non-article stubs are rejected while real articles pass."""

    # ── Should reject ─────────────────────────────────────────────────

    def test_rejects_empty(self):
        assert is_valid_article_content("") is False
        assert is_valid_article_content(None) is False

    def test_rejects_whitespace_only(self):
        assert is_valid_article_content("   \n\n  ") is False

    def test_rejects_pregled_dana_listing(self):
        text = "Pregled dana\nPregled dana (20.2.2026.)\nPregled dana (20.2.2026.)"
        assert is_valid_article_content(text) is False

    def test_rejects_pregled_dana_caps(self):
        text = "PREGLED DANA\nPregled dana (7.1.2026.)\nPregled dana (7.1.2026.)\n\nTeme"
        assert is_valid_article_content(text) is False

    def test_rejects_premium_paywall_stub(self):
        text = "Premium sadržaj\nGIULIANO DA EMPOLI I 'DOBA PREDATORA'"
        assert is_valid_article_content(text) is False

    def test_rejects_sidebar_cta(self):
        text = "možda će te zanimati"
        assert is_valid_article_content(text) is False

    def test_rejects_headline_only(self):
        text = "NJEMAČKA GAZI / Kakva haubica legendarnog vratara"
        assert is_valid_article_content(text) is False

    def test_rejects_redirect_stub(self):
        text = "If you are not redirected automatically, follow the\nlink to the new page\n."
        assert is_valid_article_content(text) is False

    def test_rejects_repeated_lines(self):
        text = "Linija A\nLinija A\nLinija B\nLinija A"
        assert is_valid_article_content(text) is False

    # ── Should accept ─────────────────────────────────────────────────

    def test_accepts_real_article(self):
        text = "Demokratska Republika Kongo plasirala se na SP pobjedom protiv Jamajke."
        assert is_valid_article_content(text) is True

    def test_accepts_article_with_quotes(self):
        text = 'Karlo je rekao: "Dobio sam dojam da je ne interesiramo ni Petar ni ja."'
        assert is_valid_article_content(text) is True

    def test_accepts_short_but_real_article(self):
        text = "Donosimo jutarnju analizu našeg Matea Kellera."
        assert is_valid_article_content(text) is True

    def test_accepts_multi_paragraph_article(self):
        text = (
            "Prvi paragraf s pravom rečenicom.\n\n"
            "Drugi paragraf koji objašnjava kontekst situacije."
        )
        assert is_valid_article_content(text) is True

    def test_accepts_article_ending_with_exclamation(self):
        text = "Ministar sporta izjavio je da će Ronaldo plakati nakon utakmice!"
        assert is_valid_article_content(text) is True

    def test_accepts_article_ending_with_question(self):
        text = "Hoće li se situacija na Bliskom istoku smiriti ikad?"
        assert is_valid_article_content(text) is True


# ═══════════════════════════════════════════════════════════════════════
# Meta-refresh redirect detection
# ═══════════════════════════════════════════════════════════════════════


class TestMetaRefreshDetection:

    def test_detects_standard_meta_refresh(self):
        html = '<meta http-equiv="refresh" content="0; url=https://www.rtl.hr/article.html">'
        m = _META_REFRESH_RE.search(html)
        assert m is not None
        assert m.group(1) == "https://www.rtl.hr/article.html"

    def test_detects_single_quote_variant(self):
        html = "<meta http-equiv='refresh' content='0; url=https://www.rtl.hr/article.html'>"
        m = _META_REFRESH_RE.search(html)
        assert m is not None
        assert m.group(1) == "https://www.rtl.hr/article.html"

    def test_handles_malformed_url_with_newline(self):
        html = '<meta http-equiv="refresh" content="0; url=https://www.rtl.hr/good.html\nhttps://www.rtl.hr/duplicate.html">'
        m = _META_REFRESH_RE.search(html)
        assert m is not None
        assert m.group(1) == "https://www.rtl.hr/good.html"
        assert "\n" not in m.group(1)

    def test_no_match_on_normal_html(self):
        html = "<html><body><p>Normal article content.</p></body></html>"
        assert _META_REFRESH_RE.search(html) is None

    def test_no_match_on_non_zero_delay(self):
        html = '<meta http-equiv="refresh" content="5; url=https://example.com/slow">'
        assert _META_REFRESH_RE.search(html) is None
