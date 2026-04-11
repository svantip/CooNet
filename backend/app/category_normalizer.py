"""Map 230+ raw article categories into ~14 normalized classes.

The raw category (from RSS tags / URL paths) is preserved in articles.category.
This module provides normalize_category() which returns a clean class name
for articles.normalized_category, or None for junk categories (horoscope,
promo, portal shows, video-only, quizzes).
"""

# ── Explicit mapping: raw category → normalized class (or None to drop) ──
# Sorted by normalized class for readability.
# Unknown raw values fall through to "Ostalo".

CATEGORY_MAP: dict[str, str | None] = {
    # ── Politika ─────────────────────────────────────────
    "Politika": "Politika",
    "Hrvatska": "Politika",
    "Eu": "Politika",

    # ── Svijet ───────────────────────────────────────────
    "Svijet": "Svijet",
    "News": "Svijet",

    # ── Regija ───────────────────────────────────────────
    "Regija": "Regija",
    "Zagreb": "Regija",
    "Istra": "Regija",
    "Pula": "Regija",
    "Rijeka": "Regija",
    "Varaždin": "Regija",
    "Vukovar 1991": "Regija",
    "Gradska-storija": "Regija",
    "Radio-rijeka": "Regija",

    # ── Gospodarstvo ─────────────────────────────────────
    "Gospodarstvo": "Gospodarstvo",
    "Ekonomija": "Gospodarstvo",
    "Biznis": "Gospodarstvo",

    # ── Sport ────────────────────────────────────────────
    "Sport": "Sport",
    "Sport-klub": "Sport",
    "Nogomet": "Sport",
    "Nogomet - ostalo": "Sport",
    "Međunarodni nogomet": "Sport",
    "Ženski nogomet domaći": "Sport",
    "Ženski nogomet strani": "Sport",
    "HNL": "Sport",
    "Prva HNL": "Sport",
    "Druga HNL": "Sport",
    "Kup HNL": "Sport",
    "Hrvatska liga": "Sport",
    "Dinamo": "Sport",
    "Hajduk": "Sport",
    "Osijek": "Sport",
    "Gorica": "Sport",
    "Istra 1961": "Sport",
    "Lokomotiva": "Sport",
    "Slaven Belupo": "Sport",
    "Liga prvaka": "Sport",
    "Europska liga": "Sport",
    "Konferencijska liga": "Sport",
    "Bundesliga": "Sport",
    "Le Championnat": "Sport",
    "Premiership": "Sport",
    "Primera": "Sport",
    "Serie A": "Sport",
    "Košarka": "Sport",
    "Kosarka": "Sport",
    "Košarka - ostalo": "Sport",
    "Međunarodna košarka": "Sport",
    "Ženska košarka": "Sport",
    "ABA liga": "Sport",
    "NBA": "Sport",
    "Euroliga": "Sport",
    "Rukomet": "Sport",
    "Rukomet - HR reprezentacije": "Sport",
    "Rukomet - Liga prvaka muški": "Sport",
    "Rukomet - Liga prvaka ženske": "Sport",
    "Rukomet - Premijer liga muški": "Sport",
    "Rukomet - ostalo": "Sport",
    "Odbojka": "Sport",
    "Odbojka - ostalo": "Sport",
    "Odbojka - ženska superliga": "Sport",
    "Vaterpolo": "Sport",
    "Vaterpolo - ostalo": "Sport",
    "Tenis": "Sport",
    "Tenis - ostalo": "Sport",
    "ATP/WTA turniri": "Sport",
    "Davis Cup": "Sport",
    "Formula 1": "Sport",
    "Skijanje": "Sport",
    "Zimski sportovi": "Sport",
    "Atletika": "Sport",
    "Plivanje": "Sport",
    "Jedrenje": "Sport",
    "Judo": "Sport",
    "Karate": "Sport",
    "Taekwondo": "Sport",
    "Boks": "Sport",
    "Gimnastika": "Sport",
    "Veslanje": "Sport",
    "Stolni tenis": "Sport",
    "Šah": "Sport",
    "Futsal": "Sport",
    "Borilački sportovi - ostalo": "Sport",
    "Ostali sportovi": "Sport",
    "Ostali sportovi 2. razina": "Sport",
    "Na rubu sporta": "Sport",
    "Transferi": "Sport",
    "HR reprezentacija": "Sport",
    "Reprezentacija": "Sport",
    "Hrvatski olimpijci": "Sport",
    "SP 2026": "Sport",
    "ZOI 2026": "Sport",
    "Gaming": "Sport",
    "FNC": "Sport",

    # ── Kronika ──────────────────────────────────────────
    "Kronika": "Kronika",
    "Crna kronika": "Kronika",
    "Crna-Kronika": "Kronika",
    "Crna-kronika": "Kronika",

    # ── Kultura ──────────────────────────────────────────
    "Kultura": "Kultura",
    "Kazaliste": "Kultura",
    "Kazalište": "Kultura",
    "Knjizevnost": "Kultura",
    "Književnost": "Kultura",
    "Glazba": "Kultura",
    "Film": "Kultura",
    "Film i televizija": "Kultura",
    "Izlozbe": "Kultura",
    "Art": "Kultura",

    # ── Tehnologija ──────────────────────────────────────
    "Tehnologija": "Tehnologija",
    "Tech": "Tehnologija",
    "Znanost": "Tehnologija",
    "Astronet": "Tehnologija",
    "Auto": "Tehnologija",
    "Automoto": "Tehnologija",
    "Domaći automoto": "Tehnologija",

    # ── Zabava ───────────────────────────────────────────
    "Show": "Zabava",
    "Showbiz": "Zabava",
    "Showbizz": "Zabava",
    "Reality": "Zabava",
    "Chill": "Zabava",
    "Fun": "Zabava",
    "Viral": "Zabava",
    "Paparazzi": "Zabava",
    "Cura dana": "Zabava",
    "Gospodin Savršeni": "Zabava",
    "Domaće zvijezde": "Zabava",
    "Strane zvijezde": "Zabava",
    "Hot": "Zabava",
    "Zvijezde": "Zabava",
    "Magazin": "Zabava",
    "Webcafe": "Zabava",
    "Planet X": "Zabava",
    "TV": "Zabava",
    "Životne ispovijesti": "Zabava",
    "Životne priče": "Zabava",
    "Zanimljivosti": "Zabava",

    # ── Životni stil ─────────────────────────────────────
    "Lifestyle": "Životni stil",
    "Fit": "Životni stil",
    "Zdravlje": "Životni stil",
    "Zdravlje-i-fitness": "Životni stil",
    "Moda-i-stil": "Životni stil",
    "Brak&veze": "Životni stil",
    "Dom&vrt": "Životni stil",
    "Dom": "Životni stil",
    "Roditeljstvo": "Životni stil",
    "Mame": "Životni stil",
    "Ljubimci": "Životni stil",
    "Shopping": "Životni stil",
    "Cooking": "Životni stil",
    "Food": "Životni stil",
    "Gastro": "Životni stil",
    "Kuhinja i recepti": "Životni stil",
    "Recepti": "Životni stil",
    "Putovanja": "Životni stil",
    "More-i-nautika": "Životni stil",
    "Turizam": "Životni stil",
    "Zena-Hr": "Životni stil",
    "Zena-hr": "Životni stil",
    "Žena.hr": "Životni stil",
    "Svijet-zivotinja": "Životni stil",

    # ── Vrijeme ──────────────────────────────────────────
    "Vrijeme": "Vrijeme",
    "Klimatske promjene": "Vrijeme",
    "Klimatske-promjene": "Vrijeme",

    # ── Kolumne ──────────────────────────────────────────
    "Kolumna": "Kolumne",
    "Kolumne": "Kolumne",
    "Komentari": "Kolumne",
    "Komnetar": "Kolumne",
    "N1 Komentar": "Kolumne",
    "N1-Komentar": "Kolumne",
    "N1-komentar": "Kolumne",

    # ── Vijesti (general / uncategorized news) ───────────
    "Vijesti": "Vijesti",
    "Danas": "Vijesti",
    "Pregled dana": "Vijesti",
    "Infokutak": "Vijesti",
    "Obavijesti": "Vijesti",
    "Manjine": "Vijesti",
    "Svaštara": "Vijesti",
    "Barkod": "Vijesti",
    "N1 INFO": "Vijesti",

    # ── None (DROP) — junk categories ────────────────────
    # Horoscope signs
    "Bik": None,
    "Blizanci": None,
    "Djevica": None,
    "Jarac": None,
    "Lav": None,
    "Ovan": None,
    "Rak": None,
    "Ribe": None,
    "Strijelac": None,
    "Škorpion": None,
    "Vaga": None,
    "Vodenjak": None,
    "Horoskop": None,
    # Promo / native / sponsored
    "Promo": None,
    "Promo-sadrzaj": None,
    "Native sadržaj": None,
    "Native-sadrzaj": None,
    "Bussiness-class-promo": None,
    "Nagradni natječaj": None,
    "Nagradni-natjecaj": None,
    "Sadrzaj-partnera": None,
    # Portal show/section names (not real categories)
    "RTL Danas": None,
    "RTL Direkt": None,
    "RTL.hr": None,
    "Rtl-Hr": None,
    "Rtl-hr": None,
    "N1 Studio uživo": None,
    "N1-specijal": None,
    "N1-teme": None,
    "Novi dan": None,
    "Stanje nacije": None,
    "Klub boraca": None,
    "Kvaka24": None,
    # Video-only / platform
    "Video": None,
    "Video dana": None,
    "Video strana": None,
    "Video-strana": None,
    "Voyo": None,
    # Quizzes
    "Kvizovi": None,
}


# ── Fuzzy lookup table (case + separator insensitive) ────────────────
def _normalize_key(s: str) -> str:
    return s.lower().replace("-", " ").replace("&", " ").replace(".", " ").strip()


_FUZZY_LOOKUP: dict[str, str | None] = {
    _normalize_key(raw): norm for raw, norm in CATEGORY_MAP.items()
}


def normalize_category(raw: str | None) -> str | None:
    """Map a raw category string to a normalized class.

    Returns:
        A normalized category name (e.g. "Sport", "Politika"),
        None for junk categories that should be hidden,
        or "Ostalo" for unknown categories.
    """
    if not raw or not raw.strip():
        return None

    raw = raw.strip()

    # Exact match
    if raw in CATEGORY_MAP:
        return CATEGORY_MAP[raw]

    # Fuzzy match (case + separator insensitive)
    key = _normalize_key(raw)
    if key in _FUZZY_LOOKUP:
        return _FUZZY_LOOKUP[key]

    return "Ostalo"
