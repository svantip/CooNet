"""NER pipeline — extract named entities from article content using spaCy."""

import logging
import re

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Article, Entity

logger = logging.getLogger("scraper.ner")

# Only keep these spaCy entity types — MISC and DERIV_PER are too noisy
ALLOWED_ENTITY_TYPES = {"PER", "ORG", "LOC"}

# Maximum entities to keep per article (ranked by mention frequency)
MAX_ENTITIES_PER_ARTICLE = 15

# Exact-match blocklist (lowercased): portal boilerplate, social platforms, news agencies
# that appear as entities but carry no analytical value.
_BLOCKLIST_EXACT = {
    # Croatian portal boilerplate
    "izdvojeno", "pogledajte video", "pogledajte", "pročitajte više",
    "pročitajte", "foto", "video", "galerija", "vijest", "vijesti",
    "hrt © hrvatska radiotelevizija", "vijest hrt-a", "hrt",
    "opširnije",
    # Social media & tech platforms
    "facebook", "instagram", "twitter", "youtube", "tiktok", "linkedin",
    "whatsapp", "telegram", "android", "ios", "iphone", "google",
    "apple", "microsoft", "amazon", "netflix", "reddit",
    # News agencies / wire services (appear as boilerplate attribution)
    "reuters", "ap", "afp", "hina", "hini", "beta",
    # News portals / media outlets (boilerplate, not analytical value)
    "rtl", "nova tv", "n1", "jutarnji list", "večernji list", "index",
    "dnevnik", "dnevnik.hr", "24sata", "slobodna dalmacija", "net.hr",
    "mirror", "the mirror", "politico", "screenshot",
    # Generic institutional nouns the model tags as PROPN
    "vlada", "sabor", "predsjednik", "ministarstvo", "sud", "državni",
    "saborski", "vladina", "vladino", "vladin",
    # Religious / generic terms
    "bog", "bože", "uskrs", "uskrse", "isus",
    # Generic nouns / adverbs / adjectives misclassified as entities
    "taman", "agresor", "savršen", "vaga", "lica",
    "hrvatski", "hrvatska radiotelevizija",
    "horor", "horror", "triler", "drama", "komedija",
    "noel", "ultimatum", "mundijal",
    "glumica", "glumac",
    # Known persistent spaCy Croatian PROPN misclassifications
    "zabe", "žabe", "žaba", "hat", "puhat", "iznenadit",
    # Photo/streaming services
    "pexels", "voyo",
    # Portal section headers
    "inozemstvu", "inozemstvo",
    # Zodiac signs (horoscope sections get NER-tagged)
    "ovan", "bik", "blizanac", "blizanci", "rak", "lav", "djevica",
    "vaga", "škorpion", "strijelac", "jarac", "vodenjak", "ribe",
    # Celestial bodies / generic location nouns
    "mjesec", "mars", "nov",
    # Adjective forms of country names (not entities themselves)
    "njemački", "francuski", "talijanski", "američki", "ruski",
    "britanski", "hrvatski",
}

# Croatian demonyms — built as a set for O(1) lookup.
# Covers masculine/feminine/plural forms.
_DEMONYM_STEMS = [
    "hrvat", "srbin", "bosanac", "amerikanac", "amerikanka",
    "nijemac", "talijan", "francuz", "rus", "iranac",
    "britanac", "australac", "zagrepčanin", "splićanin",
    "slovenac", "hrvatica", "brazilac", "španjolac",
    "ukrajinac", "ukrajinc", "mađar", "švicarac", "europljanin",
    "hrvatin",
]
_BLOCKLIST_DEMONYMS = set()
for _stem in _DEMONYM_STEMS:
    # Add common Croatian plural/feminine suffixes
    _BLOCKLIST_DEMONYMS.add(_stem)
    _BLOCKLIST_DEMONYMS.add(_stem + "i")
    _BLOCKLIST_DEMONYMS.add(_stem + "a")
    _BLOCKLIST_DEMONYMS.add(_stem + "e")

# Standalone first names too generic to be useful as entities
_BLOCKLIST_FIRST_NAMES = {
    "petar", "ivan", "marko", "ana", "mario", "josip", "tomislav",
    "tom", "karlo", "luka", "marija", "petra", "dora", "karl", "maja",
    "david", "jakov", "ante", "nikola", "slaven", "kim", "katarina",
    "mirjana",
}

# Regex patterns for blocklist (applied to lowercased text)
_BLOCKLIST_PATTERNS = [
    re.compile(r"^(©|®|™)"),                       # copyright symbols
    re.compile(r"^\d+[\.,]\d*\s*%?$"),             # pure numbers / percentages
    re.compile(r"^\d{1,2}\.\s*\w"),                # "1. something" (list items)
    re.compile(r"http[s]?://"),                     # URLs
    re.compile(r"^[A-ZŠĐČĆŽ\s]{8,}$"),            # ALL-CAPS strings ≥8 chars
    re.compile(r"\d+:\d+"),                         # score results (e.g. "Osijek 7:0")
    re.compile(r"/"),                               # any slash → attribution (V.K./HRT, Pixsell/...)
    re.compile(r"^foto\s", re.IGNORECASE),          # any "Foto ..." attribution
    re.compile(r"\bpixsell\b", re.IGNORECASE),     # photo agency attribution
    re.compile(r"\.\s*$"),                          # trailing period (e.g. "BiH.")
]

# Minimum character length for an entity to be stored
_MIN_ENTITY_LEN = 3

# ---------------------------------------------------------------------------
# Post-processing normalization
# ---------------------------------------------------------------------------

# Strip Croatian case suffixes from ALL-CAPS acronyms:
# NATO-a → NATO, EU-a → EU, HDZ-a → HDZ, SAD-u → SAD, USKOK-a → USKOK
_ACRONYM_SUFFIX_RE = re.compile(r"^([A-ZŠĐČĆŽ]{2,})-[a-zšđčćž]+\.?$")

# Known bad lemmas → canonical form (lowercased key → correct form)
_CANONICAL_MAP = {
    # Wrong lemmatizations from spaCy Croatian model
    "dinam": "Dinamo",
    "brazilo": "Brazil",
    "trump": "Donald Trump",
    "trumpu": "Donald Trump",
    "trumpa": "Donald Trump",
    "trumpov": "Donald Trump",
    "trumpovo": "Donald Trump",
    "donaldo trump": "Donald Trump",
    "donaldo trumpa": "Donald Trump",
    "donald trumpa": "Donald Trump",
    "donald trump": "Donald Trump",
    "donaldu trumpu": "Donald Trump",
    "donalad trump": "Donald Trump",
    "donalad trumpa": "Donald Trump",
    "donald trumpu": "Donald Trump",
    "donald j. trumpa": "Donald Trump",
    "donald j. trump": "Donald Trump",
    "orland": "Orlando",
    "orlandu": "Orlando",
    "konzum - biti": "Konzum",
    # Hormuz strait forms misclassified as PER
    "hormuški": "Hormuz",
    "hormuškim": "Hormuz",
    "hormušk": "Hormuz",
    # Possessive / genitive forms the lemmatizer misses
    "hajduka": "Hajduk",
    "hajdukov": "Hajduk",
    "dinamov": "Dinamo",
    "kauflandu": "Kaufland",
    "cardiffu": "Cardiff",
    "nov tv": "Nova TV",
    # Tesla (car/company) — accusative/genitive forms
    "teslu": "Tesla",
    "tesle": "Tesla",
    "tesli": "Tesla",
    "teslom": "Tesla",
    "teslin": "Tesla",
    # Osijek case forms
    "osijeka": "Osijek",
    "osijeku": "Osijek",
    "osijekom": "Osijek",
    # Rijeka case forms
    "rijeke": "Rijeka",
    "rijeci": "Rijeka",
    "rijekom": "Rijeka",
    # Split case forms
    "splita": "Split",
    "splitu": "Split",
    # Zagreb case forms
    "zagreba": "Zagreb",
    "zagrebu": "Zagreb",
    "zagrebom": "Zagreb",
    # Dražen case forms
    "draženu": "Dražen",
    "dražena": "Dražen",
    "draženom": "Dražen",
    # Venezuela case forms
    "venezuele": "Venezuela",
    "venezueli": "Venezuela",
    "venezuelom": "Venezuela",
    "venezuelo": "Venezuela",
    # Location duplicate forms
    "grenlando": "Grenland",
    "barcelone": "Barcelona",
    "barcelon": "Barcelona",
    "dubaij": "Dubai",
    "saudijskoj arabija": "Saudijska Arabija",
    "kuvajat": "Kuvajt",
    "kijeva": "Kijev",
    "kijevu": "Kijev",
    "irana": "Iran",
    "iranu": "Iran",
    "bih.": "BiH",
    "egipta": "Egipat",
    "egiptu": "Egipat",
    # Other person name case forms the lemmatizer misses
    "andree čermak": "Andrea Čermak",
    "andrea čermak": "Andrea Čermak",
    "franković": "Franković",
    "frankovića": "Franković",
    # Fix casing bugs from lemmatizer
    "ana marija kralj": "Ana Marija Kralj",
    "hrvoj ćustić": "Hrvoj Ćustić",
    "neven šantić": "Neven Šantić",
    # Variant spellings → pick one canonical form
    "hezbollah": "Hezbolah",
    "hezbollaha": "Hezbolah",
    "hezbolaha": "Hezbolah",
    # Location/building misclassified as PER
    "mirogoj": "Mirogoj",
    "kremlj": "Kremlj",
    # Canonical full names (surname → full name, + case form deduplication)
    # Croatian politicians
    "plenković": "Andrej Plenković",
    "plenkovića": "Andrej Plenković",
    "plenkoviću": "Andrej Plenković",
    "andrej plenković": "Andrej Plenković",
    "andreja plenkovića": "Andrej Plenković",
    "andreju plenkoviću": "Andrej Plenković",
    "milanović": "Zoran Milanović",
    "milanovića": "Zoran Milanović",
    "milanoviću": "Zoran Milanović",
    "zoran milanović": "Zoran Milanović",
    "zorana milanovića": "Zoran Milanović",
    "zoranu milanoviću": "Zoran Milanović",
    "tomašević": "Tomislav Tomašević",
    "tomaševića": "Tomislav Tomašević",
    "tomaševiću": "Tomislav Tomašević",
    "tomislav tomašević": "Tomislav Tomašević",
    "tomislava tomaševića": "Tomislav Tomašević",
    "dalić": "Zlatko Dalić",
    "dalića": "Zlatko Dalić",
    "daliću": "Zlatko Dalić",
    "zlatko dalić": "Zlatko Dalić",
    "zlatka dalića": "Zlatko Dalić",
    "zlatku daliću": "Zlatko Dalić",
    "anušić": "Ivan Anušić",
    "anušića": "Ivan Anušić",
    "anušiću": "Ivan Anušić",
    "ivan anušić": "Ivan Anušić",
    # Serbian / regional politicians
    "vučić": "Aleksandar Vučić",
    "vučića": "Aleksandar Vučić",
    "vučiću": "Aleksandar Vučić",
    "aleksandar vučić": "Aleksandar Vučić",
    "aleksandra vučića": "Aleksandar Vučić",
    # World leaders
    "putin": "Vladimir Putin",
    "putina": "Vladimir Putin",
    "putinu": "Vladimir Putin",
    "vladimir putin": "Vladimir Putin",
    "vladimira putina": "Vladimir Putin",
    "vladimiru putinu": "Vladimir Putin",
    "zelenski": "Volodimir Zelenski",
    "zelenskog": "Volodimir Zelenski",
    "zelenskom": "Volodimir Zelenski",
    "macron": "Emmanuel Macron",
    "macrona": "Emmanuel Macron",
    "macronu": "Emmanuel Macron",
    "orban": "Viktor Orban",
    "orbana": "Viktor Orban",
    "orbanu": "Viktor Orban",
    "viktor orban": "Viktor Orban",
    "netanyahu": "Benjamin Netanyahu",
    "netanyahua": "Benjamin Netanyahu",
    "benjamin netanyahu": "Benjamin Netanyahu",
    "nicolas maduro": "Nicolás Maduro",
    "nicolas madur": "Nicolás Maduro",
    "nicolása madura": "Nicolás Maduro",
    "nicoláso madur": "Nicolás Maduro",
    "nicoláso madura": "Nicolás Maduro",
    "madur": "Nicolás Maduro",
    "madura": "Nicolás Maduro",
    "maduru": "Nicolás Maduro",
    "maduro": "Nicolás Maduro",
    # Croatian public figures
    "thompson": "Marko Perković Thompson",
    "thompsona": "Marko Perković Thompson",
    "thompsonu": "Marko Perković Thompson",
    "marko perković thompson": "Marko Perković Thompson",
    "marka perkovića thompsona": "Marko Perković Thompson",
    "modrić": "Luka Modrić",
    "modrića": "Luka Modrić",
    "modriću": "Luka Modrić",
    "luka modrić": "Luka Modrić",
    "severina": "Severina Vučković",
    "severinu": "Severina Vučković",
    "severine": "Severina Vučković",
    # Government duplicates
    "vlada republika hrvatska": "Vlada RH",
    "vlada republike hrvatske": "Vlada RH",
}

# Entity type overrides: when spaCy assigns the wrong type (lowercased key → correct type)
_TYPE_OVERRIDE_MAP = {
    # Countries/locations mislabelled as PER
    "iran": "LOC",
    "irak": "LOC",
    "sirija": "LOC",
    "venezuela": "LOC",
    "venezuele": "LOC",
    "hormuz": "LOC",
    "hormuški": "LOC",
    "hormuškim": "LOC",
    "hormušk": "LOC",
    "grenland": "LOC",
    "gaza": "LOC",
    "gaze": "LOC",
    "gazi": "LOC",
    # Organizations mislabelled as PER or LOC
    "hamas": "ORG",
    "hezbolah": "ORG",
    "hezbollah": "ORG",
    "taliban": "ORG",
    "tesla": "ORG",
    "donald trump": "PER",
    # Locations mislabelled as ORG or PER
    "kremlj": "LOC",
    "davos": "LOC",
    "osijek": "LOC",
    "osijeka": "LOC",
    "osijeku": "LOC",
    "osijekom": "LOC",
    "pentagon": "ORG",
    "new york times": "ORG",
    "most": "ORG",
    "ndh": "ORG",
}

# Synonym groups: multiple surface forms → single canonical name (lowercased keys)
_SYNONYM_MAP = {
    "sjedinjen država": "SAD",
    "sjedinjene države": "SAD",
    "sjedinjen američki država": "SAD",
    "sjedinjene američki država": "SAD",
    "sjedinjenim američki država": "SAD",
    "amerika": "SAD",
    "sad-a": "SAD",
    "sad-u": "SAD",
    "sad-om": "SAD",
    "sad-a.": "SAD",
    "uae-a": "UAE",
    "uae-a.": "UAE",
    "uae-u": "UAE",
    "ujedinjeni arapski emirati": "UAE",
    "ujedinjenim arapskim emiratima": "UAE",
    "bosna i hercegovina": "BiH",
}


def _normalize_entity(text: str) -> str:
    """Apply post-processing normalization to an entity text."""
    stripped = text.strip()
    lower = stripped.lower()

    # 1. Check synonym map first (exact match)
    if lower in _SYNONYM_MAP:
        return _SYNONYM_MAP[lower]

    # 2. Check canonical corrections
    if lower in _CANONICAL_MAP:
        return _CANONICAL_MAP[lower]

    # 3. Strip Croatian case suffixes from acronyms (NATO-a → NATO)
    m = _ACRONYM_SUFFIX_RE.match(stripped)
    if m:
        return m.group(1)

    # 4. Remove trailing period from acronyms (EU-a. already handled above, but catch others)
    if stripped.endswith(".") and len(stripped) > 2 and stripped[:-1].isupper():
        return stripped[:-1]

    # 5. Fix multi-word entities where lemmatizer lowercased some words
    #    e.g. "Ana Marija kralj" → "Ana Marija Kralj"
    if " " in stripped and not stripped.isupper():
        words = stripped.split()
        fixed = [w[0].upper() + w[1:] if w[0].islower() and len(w) > 1 else w for w in words]
        return " ".join(fixed)

    return stripped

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


def _deduplicate_subnames(entities: list[dict]) -> list[dict]:
    """If a shorter entity's text appears as a whole word inside a longer entity
    of the same type, drop the longer one and keep the shorter (canonical) form.

    E.g. "Trump" + "Donald Trump" → keeps "Trump".
         "Plenković" + "Andrej Plenković" → keeps "Plenković".
    """
    result = []
    texts_by_type: dict[str, list[str]] = {}
    for e in entities:
        texts_by_type.setdefault(e["entity_type"], []).append(e["entity_text"])

    for e in entities:
        etype = e["entity_type"]
        etext = e["entity_text"]
        ewords = set(etext.lower().split())
        # Check if any *shorter* entity of the same type is fully contained in this one
        dominated = any(
            other != etext
            and set(other.lower().split()).issubset(ewords)
            for other in texts_by_type.get(etype, [])
        )
        if not dominated:
            result.append(e)
    return result


def _is_blocked(text: str) -> bool:
    """Return True if the entity should be discarded."""
    lower = text.lower().strip()
    if lower in _BLOCKLIST_EXACT:
        return True
    if lower in _BLOCKLIST_DEMONYMS:
        return True
    if lower in _BLOCKLIST_FIRST_NAMES:
        return True
    for pattern in _BLOCKLIST_PATTERNS:
        if pattern.search(lower):
            return True
    return False


def extract_entities(text: str) -> list[dict]:
    """Extract named entities from text, normalized, ranked by frequency, capped."""
    if not text or len(text) < 20:
        return []

    nlp = _get_nlp()

    max_len = 100_000
    if len(text) > max_len:
        text = text[:max_len]

    doc = nlp(text)

    # First pass: collect all valid entity occurrences and count frequency
    freq: dict[tuple[str, str], int] = {}        # (type, normalized_lower) → count
    first_pos: dict[tuple[str, str], int] = {}   # (type, normalized_lower) → first char offset
    display: dict[tuple[str, str], str] = {}     # (type, normalized_lower) → display text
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

        # Apply post-processing normalization
        normalized = _normalize_entity(lemma)

        if len(normalized) < _MIN_ENTITY_LEN:
            continue

        if _is_blocked(normalized):
            continue

        # Fix misclassified entity types (e.g. Iran tagged as PER → LOC)
        label = ent.label_
        type_fix = _TYPE_OVERRIDE_MAP.get(normalized.lower())
        if type_fix:
            label = type_fix

        key = (label, normalized.lower())
        freq[key] = freq.get(key, 0) + 1
        if key not in first_pos:
            first_pos[key] = ent.start_char
            # Keep the normalized form as display text (preserves original casing)
            display[key] = normalized

    # Build deduplicated entity list with frequency info
    entities = []
    for (etype, lower_text), count in freq.items():
        entities.append({
            "entity_type": etype,
            "entity_text": display[(etype, lower_text)],
            "start_char": first_pos[(etype, lower_text)],
            "end_char": first_pos[(etype, lower_text)] + len(display[(etype, lower_text)]),
            "_freq": count,
        })

    # Deduplicate subnames (e.g. "Trump" + "Donald Trump" → keep "Trump")
    entities = _deduplicate_subnames(entities)

    # Rank by mention frequency (desc), break ties by position (earlier = more important)
    entities.sort(key=lambda e: (-e["_freq"], e["start_char"]))

    # Cap at MAX_ENTITIES_PER_ARTICLE
    entities = entities[:MAX_ENTITIES_PER_ARTICLE]

    # Remove internal frequency field before returning
    for e in entities:
        del e["_freq"]

    return entities


async def process_article_ner(db: AsyncSession, article: Article):
    """Run NER on a single article and save entities."""
    if not article.content:
        return

    entities = extract_entities(article.content)

    from sqlalchemy.dialects.postgresql import insert as pg_insert
    for e in entities:
        stmt = pg_insert(Entity).values(
            article_id=article.id,
            entity_type=e["entity_type"],
            entity_text=e["entity_text"],
            start_char=e["start_char"],
            end_char=e["end_char"],
        ).on_conflict_do_nothing(constraint="uq_entity_per_article")
        await db.execute(stmt)


async def process_untagged_articles(db: AsyncSession, batch_size: int = 50):
    """Find articles without entities and run NER on them."""
    q = (
        select(Article)
        .where(Article.content.isnot(None), Article.content != "")
        .where(
            ~Article.id.in_(
                select(Entity.article_id).distinct()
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
    """Delete all entities and re-run NER with lemmatization on every article."""
    from sqlalchemy import delete

    # Clear existing entities
    await db.execute(delete(Entity))
    await db.flush()
    logger.info("Cleared all entities for reprocessing")

    # Fetch all articles with content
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
