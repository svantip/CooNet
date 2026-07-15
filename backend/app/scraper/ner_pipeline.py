"""NER pipeline — extract named entities from article content using spaCy.

Only *structural* filters live here (regex patterns, POS rules, length caps).
Exact-match cleanup (blocklists, canonical/synonym merges, type overrides)
lives in the `entity_terms` table and is applied at read time via the
`entity_canonical` materialized view. Curation happens through the
`/api/entities/terms` API — not by editing Python constants. See migration
008 and `app/scraper/legacy_lexicon.py` for the frozen seed state.
"""

import asyncio
import logging
import re

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Article, EntityMention, EntityTerm
from app.scraper.dictionary import is_dictionary_word

logger = logging.getLogger("scraper.ner")

# Only keep these spaCy entity types — MISC and DERIV_PER are too noisy
ALLOWED_ENTITY_TYPES = {"PER", "ORG", "LOC"}

# Maximum entities to keep per article (ranked by mention frequency)
MAX_ENTITIES_PER_ARTICLE = 15

# Minimum character length for an entity to be stored
_MIN_ENTITY_LEN = 3

# Croatian demonym suffix regex — catches masculine/feminine/plural forms
# in one rule instead of enumerating individual stems.
_DEMONYM_SUFFIX_RE = re.compile(
    r"(anac|anka|anin|ani|anci|anke|aci|ice|ica|anaca|anki|ankama)$"
)

# Regex patterns for blocklist (applied to lowercased text)
_BLOCKLIST_PATTERNS = [
    re.compile(r"^(©|®|™)"),                       # copyright symbols
    re.compile(r"^\d+[\.,]\d*\s*%?$"),             # pure numbers / percentages
    re.compile(r"^\d{1,2}\.\s*\w"),                # "1. something" (list items)
    re.compile(r"http[s]?://"),                     # URLs
    re.compile(r"\d+:\d+"),                         # score results (e.g. "Osijek 7:0")
    re.compile(r"/"),                               # any slash → attribution (V.K./HRT, Pixsell/...)
    re.compile(r"^foto\s", re.IGNORECASE),          # any "Foto ..." attribution
    re.compile(r"\bpixsell\b", re.IGNORECASE),     # photo agency attribution
    re.compile(r"\.\s*$"),                          # trailing period (e.g. "BiH.")
]

# ALL-CAPS check must run on *original* text (not lowered)
_ALL_CAPS_RE = re.compile(r"^[A-ZŠĐČĆŽ\s]{8,}$")

# Detect concatenated-word entities from broken HTML joins (e.g. "AtlantikaNa",
# "VišeREUTERS"). A lowercase letter immediately followed by an uppercase letter
# inside a single token is almost always garbage, except for known camelCase names.
_CONCAT_WORD_RE = re.compile(r"[a-zšđčćž][A-ZŠĐČĆŽ]")
_CAMELCASE_KNOWN = {
    "spacex", "whatsapp", "whatsappu", "youtube", "youtubeu", "youtuber",
    "tiktok", "tiktoku", "tiktoka", "linkedin", "iphone", "ipad", "macbook",
    "playstation", "gofundme", "lebron", "onlyfans", "chatgpt",
    "huffpost", "buzzfeed", "wordpress", "javascript", "typescript",
    "github", "gitlab", "bitcoin", "crowdstrike", "openai",
    "domino", "mcdonald", "mcdermid", "mckenna", "mckay", "mcnally",
    "mcgregor", "mcmahon", "mccarthy", "mclaren", "mcneil",
    "dejong", "vandijk",
    "bih", "afd",
}

# Strip Croatian case suffixes from ALL-CAPS acronyms:
# NATO-a → NATO, EU-a → EU, HDZ-a → HDZ, SAD-u → SAD, USKOK-a → USKOK
_ACRONYM_SUFFIX_RE = re.compile(r"^([A-ZŠĐČĆŽ]{2,})-[a-zšđčćž]+\.?$")


# Lazy-loaded spaCy model
_nlp = None


def _get_nlp():
    global _nlp
    if _nlp is None:
        import spacy
        try:
            _nlp = spacy.load("hr_core_news_lg")
            logger.info("Loaded spaCy model: hr_core_news_lg")
        except OSError:
            try:
                _nlp = spacy.load("hr_core_news_sm")
                logger.warning("Fell back to hr_core_news_sm (install hr_core_news_lg for better results)")
            except OSError:
                logger.error(
                    "No Croatian spaCy model found. Install with: "
                    "python -m spacy download hr_core_news_lg"
                )
                raise
    return _nlp


def _normalize_entity(text: str) -> str:
    """Apply structural normalization to an entity text.

    Only structural cleanups remain here — acronym-suffix stripping, trailing
    period removal, and re-capitalizing words the lemmatizer lowercased.
    All exact-match canonical/synonym maps have moved to the DB curation
    layer (`entity_terms.canonical_id`).
    """
    stripped = text.strip()

    # 1. Strip Croatian case suffixes from acronyms (NATO-a → NATO)
    m = _ACRONYM_SUFFIX_RE.match(stripped)
    if m:
        return m.group(1)

    # 2. Remove trailing period from acronyms (EU-a. already handled above)
    if stripped.endswith(".") and len(stripped) > 2 and stripped[:-1].isupper():
        return stripped[:-1]

    # 3. Fix multi-word entities where lemmatizer lowercased some words
    #    e.g. "Ana Marija kralj" → "Ana Marija Kralj"
    if " " in stripped and not stripped.isupper():
        words = stripped.split()
        fixed = [w[0].upper() + w[1:] if w[0].islower() and len(w) > 1 else w for w in words]
        return " ".join(fixed)

    return stripped


def _deduplicate_subnames(entities: list[dict]) -> list[dict]:
    """If a shorter entity's text appears as a whole word inside a longer entity
    of the same type, drop the shorter one and keep the longer (full-name) form.

    E.g. "Trump" + "Donald Trump" → keeps "Donald Trump".
         "Plenković" + "Andrej Plenković" → keeps "Andrej Plenković".

    When only a short form appears in the article (no longer variant), it is
    kept as-is — the DB curation layer handles merging it into the full name
    via entity_terms.canonical_id.
    """
    result = []
    texts_by_type: dict[str, list[str]] = {}
    for e in entities:
        texts_by_type.setdefault(e["entity_type"], []).append(e["entity_text"])

    for e in entities:
        etype = e["entity_type"]
        etext = e["entity_text"]
        ewords = set(etext.lower().split())
        is_substring_of_longer = any(
            other != etext
            and ewords.issubset(set(other.lower().split()))
            for other in texts_by_type.get(etype, [])
        )
        if not is_substring_of_longer:
            result.append(e)
    return result


def _is_structurally_blocked(text: str) -> bool:
    """Return True if text should be discarded based on structural rules.

    Exact-match blocklists (portal names, social platforms, common words,
    etc.) are NOT applied here — they are handled by the DB curation layer
    and filtered out by the `entity_canonical` view.
    """
    lower = text.lower().strip()
    if _DEMONYM_SUFFIX_RE.search(lower):
        return True
    for pattern in _BLOCKLIST_PATTERNS:
        if pattern.search(lower):
            return True
    # ALL-CAPS check runs on original text (not lowered)
    if _ALL_CAPS_RE.search(text.strip()):
        return True
    # Concatenated-word check (e.g. "AtlantikaNa", "VišeREUTERS")
    stripped = text.strip()
    for word in stripped.split():
        if _CONCAT_WORD_RE.search(word) and word.lower() not in _CAMELCASE_KNOWN:
            return True
    return False


def extract_entities(text: str, min_text_len: int = 20) -> list[dict]:
    """Extract named entities from text, normalized, ranked by frequency, capped.

    `min_text_len` guards against running the model on trivially short input.
    Title extraction (for the `in_title` flag) passes a low value since headlines
    are short but still worth scanning.
    """
    if not text or len(text) < min_text_len:
        return []

    nlp = _get_nlp()

    max_len = 100_000
    if len(text) > max_len:
        text = text[:max_len]

    doc = nlp(text)

    # First pass: collect all valid entity occurrences and count frequency
    freq: dict[tuple[str, str], int] = {}
    first_pos: dict[tuple[str, str], int] = {}
    display: dict[tuple[str, str], str] = {}
    for ent in doc.ents:
        if ent.label_ not in ALLOWED_ENTITY_TYPES:
            continue

        # Use lemma for canonical form, fall back to surface text
        lemma = (ent.lemma_ or ent.text).strip()
        if lemma:
            lemma = lemma[0].upper() + lemma[1:]

        if len(lemma) < _MIN_ENTITY_LEN:
            continue

        if ent.root.pos_ == "NOUN":
            continue

        # Single-word PER: reject if POS is ADJ, ADV, or VERB (likely misclassified)
        if (len(ent) == 1 and ent.label_ == "PER"
                and ent.root.pos_ in ("ADJ", "ADV", "VERB")):
            continue

        normalized = _normalize_entity(lemma)

        if len(normalized) < _MIN_ENTITY_LEN:
            continue

        if _is_structurally_blocked(normalized):
            continue

        key = (ent.label_, normalized.lower())
        freq[key] = freq.get(key, 0) + 1
        if key not in first_pos:
            first_pos[key] = ent.start_char
            display[key] = normalized

    entities = []
    for (etype, lower_text), count in freq.items():
        entities.append({
            "entity_type": etype,
            "entity_text": display[(etype, lower_text)],
            "start_char": first_pos[(etype, lower_text)],
            "end_char": first_pos[(etype, lower_text)] + len(display[(etype, lower_text)]),
            "_freq": count,
        })

    entities = _deduplicate_subnames(entities)
    entities.sort(key=lambda e: (-e["_freq"], e["start_char"]))
    entities = entities[:MAX_ENTITIES_PER_ARTICLE]

    for e in entities:
        del e["_freq"]

    return entities


async def _upsert_term(db: AsyncSession, entity_type: str, entity_text: str) -> int:
    """Upsert an (entity_type, entity_text) into entity_terms and return its id.

    Uses ON CONFLICT DO UPDATE (no-op update on entity_type) so RETURNING works
    for both the insert and the conflict case.
    """
    stmt = (
        pg_insert(EntityTerm)
        .values(
            entity_type=entity_type,
            entity_text=entity_text,
            is_dict_word=is_dictionary_word(entity_text),
        )
        .on_conflict_do_update(
            constraint="uq_entity_terms_type_text",
            set_={"entity_type": entity_type},
        )
        .returning(EntityTerm.id)
    )
    return await db.scalar(stmt)


def _title_entity_keys(title: str | None) -> set[tuple[str, str]]:
    """Normalized (entity_type, lowercased text) keys of entities in a title.

    Extracted through the same pipeline as the body, so lemmatization collapses
    declined title forms (``Plenkovića``) onto the same key as the body
    (``plenković``) — matching is on normalized forms, not raw substrings.
    """
    if not title:
        return set()
    return {
        (e["entity_type"], e["entity_text"].lower())
        for e in extract_entities(title, min_text_len=1)
    }


async def process_article_ner(db: AsyncSession, article: Article):
    """Run NER on a single article and save entity mentions."""
    if not article.content:
        return

    entities = await asyncio.to_thread(extract_entities, article.content)
    title_keys = await asyncio.to_thread(_title_entity_keys, article.title)

    for e in entities:
        term_id = await _upsert_term(db, e["entity_type"], e["entity_text"])
        in_title = (e["entity_type"], e["entity_text"].lower()) in title_keys
        await db.execute(
            pg_insert(EntityMention).values(
                article_id=article.id,
                term_id=term_id,
                start_char=e["start_char"],
                end_char=e["end_char"],
                in_title=in_title,
            )
        )


async def process_untagged_articles(db: AsyncSession, batch_size: int = 50):
    """Find articles without mentions and run NER on them."""
    q = (
        select(Article)
        .where(Article.content.isnot(None), Article.content != "")
        .where(
            ~Article.id.in_(
                select(EntityMention.article_id).distinct()
            )
        )
        .limit(batch_size)
    )
    result = await db.execute(q)
    articles = result.scalars().all()

    if not articles:
        logger.info("No untagged articles found")
        return 0

    logger.info(f"Processing NER for {len(articles)} articles...")
    for article in articles:
        try:
            await process_article_ner(db, article)
        except Exception as e:
            logger.error(f"NER failed for article {article.id}: {e}")

    await db.commit()
    logger.info(f"NER complete for {len(articles)} articles")
    return len(articles)


async def reprocess_all_entities(db: AsyncSession, batch_size: int = 100) -> int:
    """Delete all mentions and re-run NER on every article.

    Note: `entity_terms` is NOT truncated — curation state (blocked,
    canonical_id, curated_at) is preserved across reprocess runs. New NER
    output simply upserts back into the same term rows.
    """
    from sqlalchemy import delete

    await db.execute(delete(EntityMention))
    await db.flush()
    logger.info("Cleared all entity mentions for reprocessing")

    q = select(Article).where(Article.content.isnot(None), Article.content != "")
    result = await db.execute(q)
    articles = list(result.scalars().all())

    total = len(articles)
    logger.info(f"Reprocessing NER for {total} articles...")

    processed = 0
    for article in articles:
        try:
            await process_article_ner(db, article)
            processed += 1
            if processed % batch_size == 0:
                await db.flush()
                logger.info(f"  {processed}/{total}...")
        except Exception as e:
            logger.error(f"NER failed for article {article.id}: {e}")

    await db.commit()
    logger.info(f"NER reprocessing complete: {processed}/{total} articles")
    return processed
