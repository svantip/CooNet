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

# Exact-match blocklist (lowercased): items that can't be caught by structural
# regex rules — portal names, platforms, agencies, and persistent misclassifications.
_BLOCKLIST_EXACT = {
    # Croatian portal boilerplate
    "izdvojeno", "pogledajte video", "pogledajte", "pročitajte više",
    "pročitajte", "foto", "video", "galerija", "vijest", "vijesti",
    "hrt © hrvatska radiotelevizija", "vijest hrt-a", "hrt",
    "opširnije",
    # Social media & tech platforms
    "facebook", "instagram", "twitter", "youtube", "tiktok", "linkedin",
    "whatsapp", "telegram", "google", "reddit",
    # News agencies / wire services
    "reuters", "ap", "afp", "hina", "hini", "beta",
    # News portals / media outlets
    "rtl", "nova tv", "n1", "jutarnji list", "večernji list", "index",
    "dnevnik", "dnevnik.hr", "24sata", "slobodna dalmacija", "net.hr",
    "mirror", "the mirror", "politico", "screenshot",
    # Generic institutional nouns the model tags as PROPN
    "vlada", "sabor", "predsjednik", "ministarstvo", "sud",
    # Generic nouns / adjectives misclassified as entities
    "glumica", "glumac", "hrvatski", "hrvatska radiotelevizija",
    # Religious / generic terms
    "bog", "bože", "uskrs", "uskrsa", "uskrse", "uskrsu", "isus",
    # Known persistent spaCy Croatian PROPN misclassifications
    "zabe", "žabe", "žaba", "hat", "ham", "puhat", "iznenadit", "freemail", "dugokosa",
    # Photo/streaming services
    "pexels", "voyo",
    # Zodiac signs (horoscope sections get NER-tagged)
    "ovan", "bik", "blizanac", "blizanci", "rak", "lav", "djevica",
    "vaga", "škorpion", "strijelac", "jarac", "vodenjak", "ribe",
    # Celestial bodies / generic location nouns
    "mjesec", "mars",
}

# Croatian demonym suffix regex — catches masculine/feminine/plural forms
# in one rule instead of enumerating individual stems.
_DEMONYM_SUFFIX_RE = re.compile(
    r"(anac|anka|anin|ani|anci|anke|aci|ice|ica|anaca|anki|ankama)$"
)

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
    re.compile(r"\d+:\d+"),                         # score results (e.g. "Osijek 7:0")
    re.compile(r"/"),                               # any slash → attribution (V.K./HRT, Pixsell/...)
    re.compile(r"^foto\s", re.IGNORECASE),          # any "Foto ..." attribution
    re.compile(r"\bpixsell\b", re.IGNORECASE),     # photo agency attribution
    re.compile(r"\.\s*$"),                          # trailing period (e.g. "BiH.")
]

# ALL-CAPS check must run on *original* text (not lowered) — separate from above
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

# Common Croatian words that spaCy misclassifies as PER due to sentence-initial
# capitalization or other context cues. Checked only for single-word PER entities.
_CROATIAN_COMMON_WORDS = {
    # Weather / nature
    "bura", "vjetar", "kiša", "snijeg", "oluja", "grmljavina", "suša", "mraz",
    "potres", "poplava",
    # Common nouns / adjectives the model tags as PROPN
    "golema", "strava", "anketa", "komentar", "vremenska", "press",
    "fotolia", "bliskom", "novinar", "novinarka",
    "izbori", "referendum", "proglasit", "proglašen",
    # Adverbs / function words
    "gdje", "kada", "kako", "zašto", "odakle", "dokle",
    # Generic person/role nouns
    "heroj", "žrtva", "svjedok", "napadač", "branitelj", "ministar",
    "župan", "gradonačelnik", "ravnatelj", "redar",
    # Croatian ethnonyms not caught by suffix regex (irregular forms)
    "englez", "engleza", "englezu", "englezi", "francuskinja",
    "židov", "židova", "židovi",
    # Demonym case forms the suffix regex misses
    "hrvatima", "amerikance", "nijemce",
    # Calendar / time
    "utorak", "srijeda", "četvrtak", "petak", "subota", "nedjelja",
    "ponedjeljak", "siječanj", "veljača", "ožujak", "travanj", "svibanj",
    "lipanj", "srpanj", "kolovoz", "rujan", "listopad", "studeni", "prosinac",
    # Genre / media terms
    "horor", "horror", "triler", "drama", "komedija",
    # Misc common words seen in garbage output
    "noel", "ultimatum", "mundijal", "taman", "agresor", "savršen", "lica",
    "inozemstvu", "inozemstvo", "nov",
}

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

# ---------------------------------------------------------------------------
# Croatian case-form generator for type overrides
# ---------------------------------------------------------------------------

def _generate_case_forms(base: str, gender: str = "m") -> list[str]:
    """Generate common Croatian case forms for a noun.

    gender values:
      "m"     — masculine consonant-ending (Zagreb, Iran, Split)
      "f_a"   — feminine -a ending (Ukrajina, Amerika, Ankara)
      "f_ija" — feminine -ija ending (Srbija, Italija, Australija)
      "n"     — neuter -o/-e ending (Kosovo)
    """
    lower = base.lower()
    forms = [lower]

    if gender == "m":
        forms += [lower + s for s in ("a", "u", "om", "e", "i")]
    elif gender == "f_a":
        stem = lower[:-1]
        forms += [stem + s for s in ("e", "i", "u", "om")]
    elif gender == "f_ija":
        stem = lower[:-3]  # remove -ija
        forms += [stem + s for s in ("ije", "iji", "iju", "ijom")]
    elif gender == "n":
        stem = lower[:-1]
        forms += [stem + s for s in ("a", "u", "om")]

    return forms


# Locations that frequently get mistyped as PER — auto-generate all case forms
_LOCATION_TYPE_SEEDS: list[tuple[str, str]] = [
    # (base_form, gender)
    # Countries — masculine
    ("Iran", "m"), ("Irak", "m"), ("Katar", "m"), ("Libanon", "m"),
    ("Jemen", "m"), ("Pakistan", "m"), ("Afganistan", "m"),
    ("Kazahstan", "m"), ("Uzbekistan", "m"), ("Egipat", "m"),
    ("Brazil", "m"), ("Cipar", "m"),
    # Cities — masculine
    ("Washington", "m"), ("Teheran", "m"), ("Bagdad", "m"),
    ("Damask", "m"), ("Beirut", "m"), ("Vukovar", "m"),
    ("Dubrovnik", "m"), ("Osijek", "m"), ("Zadar", "m"),
    ("Šibenik", "m"), ("Karlovac", "m"), ("Varaždin", "m"),
    ("Sisak", "m"), ("Knin", "m"), ("Mostar", "m"),
    # Countries — feminine -a
    ("Ukrajina", "f_a"), ("Ankara", "f_a"), ("Palma", "f_a"),
    ("Gazeta", "f_a"),
    # Countries — feminine -ija
    ("Srbija", "f_ija"), ("Rusija", "f_ija"), ("Turska", "f_a"),
    ("Australija", "f_ija"), ("Bolivija", "f_ija"), ("Kolumbija", "f_ija"),
    # Regions/other
    ("Grenland", "m"), ("Davos", "m"), ("Kremlj", "m"),
]

# Entity type overrides: when spaCy assigns the wrong type (lowercased key → correct type)
_TYPE_OVERRIDE_MAP: dict[str, str] = {
    # Organizations mislabelled as PER or LOC
    "hamas": "ORG",
    "hezbolah": "ORG",
    "hezbollah": "ORG",
    "taliban": "ORG",
    "tesla": "ORG",
    "donald trump": "PER",
    "pentagon": "ORG",
    "new york times": "ORG",
    "most": "ORG",
    "ndh": "ORG",
    # Manually specified location forms not covered by the generator
    "hormuz": "LOC",
    "hormuški": "LOC",
    "hormuškim": "LOC",
    "hormušk": "LOC",
    "gaza": "LOC",
    "gaze": "LOC",
    "gazi": "LOC",
}

# Auto-populate location overrides from case-form generator
for _base, _gender in _LOCATION_TYPE_SEEDS:
    for _form in _generate_case_forms(_base, _gender):
        _TYPE_OVERRIDE_MAP.setdefault(_form, "LOC")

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


def _is_blocked(text: str, entity_type: str = "") -> bool:
    """Return True if the entity should be discarded."""
    lower = text.lower().strip()
    if lower in _BLOCKLIST_EXACT:
        return True
    if _DEMONYM_SUFFIX_RE.search(lower):
        return True
    if lower in _BLOCKLIST_FIRST_NAMES:
        return True
    # Single-word PER entities: check against common Croatian words
    if entity_type == "PER" and " " not in lower and lower in _CROATIAN_COMMON_WORDS:
        return True
    for pattern in _BLOCKLIST_PATTERNS:
        if pattern.search(lower):
            return True
    # ALL-CAPS check runs on original text (not lowered)
    if _ALL_CAPS_RE.search(text.strip()):
        return True
    # Concatenated-word check (e.g. "AtlantikaNa", "VišeREUTERS")
    # Check each word individually — multi-word entities like "LeBron James" are fine
    # if the camelCase word itself is whitelisted.
    stripped = text.strip()
    for word in stripped.split():
        if _CONCAT_WORD_RE.search(word) and word.lower() not in _CAMELCASE_KNOWN:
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

        # Single-word PER: reject if POS is ADJ, ADV, or VERB (likely misclassified)
        if (len(ent) == 1 and ent.label_ == "PER"
                and ent.root.pos_ in ("ADJ", "ADV", "VERB")):
            continue

        # Apply post-processing normalization
        normalized = _normalize_entity(lemma)

        if len(normalized) < _MIN_ENTITY_LEN:
            continue

        if _is_blocked(normalized, entity_type=ent.label_):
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
