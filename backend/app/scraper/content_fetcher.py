import asyncio
import re
from concurrent.futures import ThreadPoolExecutor

import httpx
import trafilatura


_client = httpx.AsyncClient(
    timeout=15,
    headers={"User-Agent": "Mozilla/5.0"},
    follow_redirects=True,
)

_executor = ThreadPoolExecutor(max_workers=8)

# ── Ad / boilerplate patterns to strip from extracted text ───────────
# Each pattern is compiled with MULTILINE and IGNORECASE where needed.
_JUNK_PATTERNS: list[re.Pattern[str]] = [
    # Standalone "Oglas" lines (ad slot markers, mainly N1)
    re.compile(r"^\s*Oglas\s*$", re.MULTILINE),
    # Comment-section CTAs
    re.compile(
        r"^\s*Kakvo je tvoje mišljenje o ovome\??\s*$", re.MULTILINE
    ),
    re.compile(
        r"^\s*Pridruži se raspravi ili pročitaj komentare\s*$", re.MULTILINE
    ),
    # "Read more" / related-article headers
    re.compile(r"^\s*Pročitajte još\s*$", re.MULTILINE),
    # Footer sections — everything from these markers onward is junk
    re.compile(r"\n\s*Najčitanije\s*$.*", re.MULTILINE | re.DOTALL | re.IGNORECASE),
    re.compile(r"\n\s*Najnovije\s*$.*", re.MULTILINE | re.DOTALL),
    # Articles that start with sidebar content (no real article text)
    re.compile(r"\A\s*Najčitanije\s*\n.*", re.DOTALL | re.IGNORECASE),
    # Net.hr / Voyo paywall banners
    re.compile(
        r"^\s*NET I VOYO\s*/?\s*\n.*?bez oglasa!?\s*$",
        re.MULTILINE | re.IGNORECASE,
    ),
    # Inline video prompts (standalone or with trailing title on same line)
    re.compile(r"^\s*POGLEDAJTE VIDEO\s*:?.*$", re.MULTILINE),
    re.compile(r"^\s*[Pp]ogledajte video\s*$", re.MULTILINE),
    # Related-articles footer (24sata etc.) — everything after is junk
    re.compile(r"\n\s*Još iz rubrike\s*$.*", re.MULTILINE | re.DOTALL),
    # Sponsored content labels
    re.compile(r"^\s*SPONZORIRANI\s+SADRŽAJ\s*$", re.MULTILINE | re.IGNORECASE),
    re.compile(r"^\s*REKLAMA\s*$", re.MULTILINE | re.IGNORECASE),
    # 24sata: topic-follow CTAs (footer)
    re.compile(
        r"^\s*Odaberi temu koju želiš pratiti\s*$", re.MULTILINE
    ),
    re.compile(
        r"^\s*Primaj sve nove vijesti o temi i budi u tijeku\.?\s*$",
        re.MULTILINE,
    ),
    # 24sata: reading-time widget  ("Čitanje članka:\n< 1\nmin")
    re.compile(
        r"^\s*Čitanje članka:\s*\n\s*<?\.?\s*\d+\s*\n\s*min\s*$",
        re.MULTILINE,
    ),
    # 24sata: PLUS+ premium marker
    re.compile(r"^\s*PLUS\+\s*$", re.MULTILINE),
    # dnevnik.hr: sidebar "three stories" block — everything after is junk
    re.compile(
        r"tri vijesti o kojima se priča.*",
        re.DOTALL | re.IGNORECASE,
    ),
    # dnevnik.hr: notification toggle footer — everything after is junk
    re.compile(
        r"\n\s*Obavijesti uključene\s*$.*",
        re.MULTILINE | re.DOTALL,
    ),
    # net.hr: comment policy boilerplate
    re.compile(
        r"\n?\s*Komentiranje na Net\.hr dozvoljeno je samo registriranim.*",
        re.DOTALL,
    ),
    # net.hr: "EKSKLUZIVNO ZA NET.HR" promo banner injected into articles
    re.compile(
        r"^\s*EKSKLUZIVNO ZA NET\.HR\s*/?\s*\n.*?(?=\n\n|\Z)",
        re.MULTILINE | re.DOTALL | re.IGNORECASE,
    ),
    # index.hr: footer boilerplate ("Ovo je . Homepage nacije. ovdje. ...")
    re.compile(
        r"\n\s*Ovo je\s*\.?\s*\n\s*Homepage nacije\.?\s*\n.*",
        re.DOTALL | re.IGNORECASE,
    ),
    # index.hr: "Učitavanje komentara" footer
    re.compile(r"\n\s*Učitavanje komentara\s*$.*", re.MULTILINE | re.DOTALL),
    # index.hr: CTA footer ("Imate važnu priču? Javite se...")
    re.compile(
        r"\n\s*Imate važnu priču\?.*",
        re.DOTALL | re.IGNORECASE,
    ),
    # index.hr: "Želite raditi na Indexu?" footer
    re.compile(
        r"\n\s*Želite raditi na Indexu\?.*",
        re.DOTALL | re.IGNORECASE,
    ),
    # index.hr: "Atraktivne fotografije i videe plaćamo"
    re.compile(
        r"^\s*Atraktivne fotografije i videe plaćamo\.?\s*$",
        re.MULTILINE | re.IGNORECASE,
    ),
    # index.hr: "Tražimo sadržaj koji bi Vas mogao zanimati" recommendation widget
    re.compile(
        r"\n\s*Tražimo sadržaj koji\s*$.*",
        re.MULTILINE | re.DOTALL,
    ),
    # index.hr: "Izdvojeno" section — everything after is recommended articles
    re.compile(
        r"\n\s*Izdvojeno\s*$.*",
        re.MULTILINE | re.DOTALL,
    ),
    # "možda će te zanimati" as trailing boilerplate (strip it, don't reject whole article)
    re.compile(
        r"\n\s*možda će te zanimati\s*$.*",
        re.MULTILINE | re.DOTALL | re.IGNORECASE,
    ),
    # vijesti.hrt.hr: app promo + copyright footer (two entry points)
    re.compile(
        r"\n\s*Vijesti HRT-a pratite na svojim pametnim telefonima.*",
        re.DOTALL,
    ),
    re.compile(
        r"\n.*slušajte na svojim pametnim telefonima.*",
        re.DOTALL,
    ),
    re.compile(
        r"\n\s*Autorska prava\s*-\s*HRT\s*©.*",
        re.DOTALL,
    ),
    # vecernji.hr: comment policy boilerplate — everything after is junk
    re.compile(
        r"\n\s*Još nema komentara\s*$.*",
        re.MULTILINE | re.DOTALL,
    ),
    re.compile(
        r"\n.*Komentiranje na web portalu.*Vecernji\.hr.*",
        re.DOTALL | re.IGNORECASE,
    ),
    re.compile(
        r"\n\s*Za komentiranje je potrebna prijava.*",
        re.DOTALL,
    ),
    # vecernji.hr: trailing footer sections
    re.compile(
        r"\n\s*Ne propustite\s*$.*",
        re.MULTILINE | re.DOTALL,
    ),
    re.compile(
        r"\n\s*Još iz kategorije\s*$.*",
        re.MULTILINE | re.DOTALL,
    ),
]

# Collapse 3+ consecutive newlines into 2
_EXCESS_NEWLINES = re.compile(r"\n{3,}")

# ── User-defined extra patterns (loaded from DB at runtime) ───────────
_extra_patterns: list[re.Pattern[str]] = []


ACTION_LITERAL_REMOVE = "literal_remove"
ACTION_CUT_FROM_MARKER = "cut_from_marker"


def _compile_one(pattern: str, action_type: str) -> re.Pattern[str]:
    """Compile a single user-defined pattern according to its action_type."""
    escaped = re.escape(pattern)
    if action_type == ACTION_CUT_FROM_MARKER:
        # Strip the marker line and everything after it to end-of-content.
        # Mirrors built-in tail-cut regexes (see _JUNK_PATTERNS above).
        return re.compile(
            r"\n\s*" + escaped + r"\s*$.*",
            re.MULTILINE | re.DOTALL | re.IGNORECASE,
        )
    return re.compile(escaped, re.IGNORECASE)


def compile_extra_patterns(
    patterns: list[tuple[str, str]],
) -> list[re.Pattern[str]]:
    """Compile user-defined patterns into regex objects.

    Each entry is ``(pattern_text, action_type)`` where action_type is one of
    ``literal_remove`` or ``cut_from_marker``.
    """
    return [
        _compile_one(p, action_type)
        for p, action_type in patterns
        if p.strip()
    ]


def set_extra_patterns(patterns: list[tuple[str, str]]) -> None:
    """Load user-defined patterns from the database.

    Called by the scraper worker before each scrape cycle.  Each entry is a
    ``(pattern_text, action_type)`` tuple loaded from ``junk_patterns``.
    """
    global _extra_patterns
    _extra_patterns = compile_extra_patterns(patterns)

# ── Fix missing spaces between concatenated words ─────────────────────
# Trafilatura sometimes joins adjacent HTML block elements without
# whitespace, producing "AtlantikaNa" or "u tijekuRat".
# Insert a space at lowercase→uppercase transitions, EXCEPT for known
# camelCase words (brand names, abbreviations, etc.).
_CAMEL_SPLIT_RE = re.compile(r"([a-zšđčćž])([A-ZŠĐČĆŽ])")
_CAMELCASE_WHITELIST = {
    # Brand names / tech
    "SpaceX", "WhatsApp", "WhatsAppu", "YouTube", "YouTubeu", "YouTuber",
    "TikTok", "TikToku", "TikToka", "LinkedIn", "iPhone", "iPad", "MacBook",
    "PlayStation", "GoFundMe", "LeBron", "OnlyFans", "ChatGPT",
    "HuffPost", "BuzzFeed", "WordPress", "JavaScript", "TypeScript",
    "GitHub", "GitLab", "BitCoin", "CrowdStrike", "OpenAI",
    # Croatian media / brands
    "DOMiNO", "HotelsCombined", "eVisa",
    # Irish/Scottish names
    "McDonald", "McDermid", "McKenna", "McKay", "McNally", "McGregor",
    "McMahon", "McCarthy", "McLaren",
    # Dutch/German names
    "DeJong", "VanDijk",
}
# Build a set of lowercase versions for fast lookup during replacement
_CAMELCASE_WHITELIST_LOWER = {w.lower() for w in _CAMELCASE_WHITELIST}


def _fix_missing_spaces(text: str) -> str:
    """Insert spaces at lowercase→uppercase boundaries (broken HTML joins)."""
    # Find all camelCase transition positions and fix them unless whitelisted
    result = []
    last_end = 0
    for m in _CAMEL_SPLIT_RE.finditer(text):
        start = m.start()
        # Extract surrounding word to check whitelist
        # Find word boundaries around the match
        word_start = start
        while word_start > 0 and text[word_start - 1].isalpha():
            word_start -= 1
        word_end = m.end()
        while word_end < len(text) and text[word_end].isalpha():
            word_end += 1
        word = text[word_start:word_end]
        if word.lower() in _CAMELCASE_WHITELIST_LOWER:
            continue
        # Insert space at the transition
        result.append(text[last_end:start + 1])
        result.append(" ")
        last_end = start + 1
    result.append(text[last_end:])
    return "".join(result)


def clean_article_text(
    text: str,
    extra_patterns: list[re.Pattern[str]] | None = None,
) -> str:
    """Remove ad markers, boilerplate footers, and CTA noise from article text.

    When *extra_patterns* is provided it is used instead of the module-level
    ``_extra_patterns`` global, avoiding race conditions between concurrent
    callers (e.g. background reprocess vs. scheduled scrape).
    """
    for pat in _JUNK_PATTERNS:
        text = pat.sub("", text)
    for pat in (extra_patterns if extra_patterns is not None else _extra_patterns):
        text = pat.sub("", text)
    text = _fix_missing_spaces(text)
    text = _EXCESS_NEWLINES.sub("\n\n", text)
    return text.strip()


# ── Content quality validation ────────────────────────────────────────
# Detects pages where trafilatura extracted *something* but it's not a
# real article: video show listings, paywall stubs, redirect leftovers,
# sidebar-only extractions, etc.

# A real sentence: at least 20 chars ending in sentence-final punctuation,
# containing at least one space (i.e. more than one word).
_SENTENCE_RE = re.compile(r"[A-Za-zČĆŽŠĐčćžšđ].{18,}[.!?…\"\u201D]")

# Known non-article content signatures (checked against full text, case-insensitive)
_NON_ARTICLE_PATTERNS = [
    re.compile(r"^\s*(PREGLED DANA|Pregled dana)\b", re.IGNORECASE),
    re.compile(r"^\s*Premium sadržaj\s*$", re.MULTILINE | re.IGNORECASE),
    # Quiz-only pages: CTA to play the quiz (not articles *about* quiz shows)
    re.compile(r"Provjeri svoje znanje na ovom kvizu", re.IGNORECASE),
    re.compile(r"pripremili smo za vas kviz", re.IGNORECASE),
]


def is_valid_article_content(text: str) -> bool:
    """Return True if the text looks like a real article, not a stub or listing.

    Checks:
      1. Known non-article patterns → reject immediately.
      2. Must contain at least one real sentence (20+ chars with punctuation).
         Headlines, dates, labels, and CTAs never form full sentences.
      3. High line-duplication ratio → repeated title listings (Pregled dana).
    """
    if not text or not text.strip():
        return False

    # Check known junk signatures
    for pat in _NON_ARTICLE_PATTERNS:
        if pat.search(text):
            return False

    # Must have at least one real sentence
    if not _SENTENCE_RE.search(text):
        return False

    # Detect repeated-line content (e.g. "Pregled dana" listed 3 times)
    lines = [ln.strip() for ln in text.strip().splitlines() if ln.strip()]
    if lines and len(set(lines)) <= len(lines) * 0.5:
        return False

    return True


# Detect <meta http-equiv="refresh"> redirects (net.hr → rtl.hr etc.)
# Stop at whitespace too — some pages have malformed URLs with newlines
_META_REFRESH_RE = re.compile(
    r'<meta\s+http-equiv=["\']refresh["\']\s+content=["\']0;\s*url=([^\s"\']+)',
    re.IGNORECASE,
)


def _extract_sync(html: str) -> tuple[str, str]:
    """Run trafilatura extraction (CPU-bound) synchronously.

    Returns (raw_text, cleaned_text). Both are empty strings on failure.
    raw_text is the trafilatura output before clean_article_text(); cleaned_text
    has all junk patterns applied and passes is_valid_article_content().
    """
    text = trafilatura.extract(html, include_comments=False, include_tables=False)
    if not text or len(text) < 50:
        return "", ""
    cleaned = clean_article_text(text)
    if not is_valid_article_content(cleaned):
        return "", ""
    return text, cleaned


async def _follow_meta_refresh(html: str, max_hops: int = 5) -> str | None:
    """Follow meta-refresh redirect chains (net.hr → net.hr → zena.net.hr etc.)."""
    current = html
    for _ in range(max_hops):
        m = _META_REFRESH_RE.search(current[:2000])
        if not m:
            # No more redirects — return final page if we followed at least one
            return current if current is not html else None
        target_url = m.group(1)
        try:
            resp = await _client.get(target_url)
            if resp.status_code != 200:
                return None
            current = resp.text
        except Exception:
            return None
    return current


async def _fetch_and_extract(html: str, loop) -> tuple[str, str]:
    """Try extracting from HTML; if it's a redirect stub, follow and retry.

    Returns (raw_text, cleaned_text).
    """
    redirected = await _follow_meta_refresh(html)
    if redirected:
        html = redirected

    raw, cleaned = await loop.run_in_executor(_executor, _extract_sync, html)
    return raw, cleaned


async def _fetch_article_content_pair(url: str) -> tuple[str, str]:
    """Fetch and extract article content, returning (raw_text, cleaned_text)."""
    loop = asyncio.get_running_loop()

    # Attempt 1: trafilatura's own fetcher (in thread pool — it's blocking)
    try:
        downloaded = await loop.run_in_executor(
            _executor, trafilatura.fetch_url, url
        )
        if downloaded:
            raw, cleaned = await _fetch_and_extract(downloaded, loop)
            if cleaned:
                return raw, cleaned
    except Exception:
        pass

    # Attempt 2: fetch with httpx, then extract
    try:
        resp = await _client.get(url)
        if resp.status_code == 200:
            raw, cleaned = await _fetch_and_extract(resp.text, loop)
            if cleaned:
                return raw, cleaned
    except Exception:
        pass

    return "", ""


async def fetch_article_content(url: str) -> str:
    """Extract full article text with fallback. Returns cleaned content only."""
    _, cleaned = await _fetch_article_content_pair(url)
    return cleaned


async def fetch_articles_content_batch(
    urls: list[str], max_concurrent: int = 8
) -> dict[str, str]:
    """Fetch content for multiple URLs concurrently. Returns {url: cleaned_content}."""
    semaphore = asyncio.Semaphore(max_concurrent)
    results: dict[str, str] = {}

    async def _fetch(url: str):
        async with semaphore:
            results[url] = await fetch_article_content(url)

    await asyncio.gather(*[_fetch(url) for url in urls])
    return results


async def fetch_articles_content_with_raw(
    urls: list[str], max_concurrent: int = 8
) -> dict[str, tuple[str, str]]:
    """Fetch content for multiple URLs concurrently.

    Returns {url: (raw_text, cleaned_text)}. raw_text is the trafilatura output
    before clean_article_text(); store it as Article.raw_content to enable
    reversible junk pattern operations.
    """
    semaphore = asyncio.Semaphore(max_concurrent)
    results: dict[str, tuple[str, str]] = {}

    async def _fetch(url: str):
        async with semaphore:
            results[url] = await _fetch_article_content_pair(url)

    await asyncio.gather(*[_fetch(url) for url in urls])
    return results
