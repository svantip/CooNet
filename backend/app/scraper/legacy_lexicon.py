"""Frozen snapshot of the pre-normalization NER cleanup lexicons.

Before migration 008 the entity-cleanup rules lived as Python constants inside
`ner_pipeline.py` and were applied at write time. Migration 008 normalizes the
schema (`entity_terms` + `entity_mentions`) and moves curation to the DB layer,
but it still needs these dictionaries to seed the initial curation state on
existing databases and on fresh installs.

This module is a frozen historical artifact — do not edit. Runtime curation
now lives in the `entity_terms` table. New cleanup goes through the
`/api/entities/terms` curation API, not this file.
"""

# ---------------------------------------------------------------------------
# Exact-match blocklist (lowercased surface forms applicable to any type)
# ---------------------------------------------------------------------------

BLOCKLIST_EXACT: set[str] = {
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


# ---------------------------------------------------------------------------
# Blocklist specifically for single-word PER entities
# ---------------------------------------------------------------------------

BLOCKLIST_FIRST_NAMES: set[str] = {
    "petar", "ivan", "marko", "ana", "mario", "josip", "tomislav",
    "tom", "karlo", "luka", "marija", "petra", "dora", "karl", "maja",
    "david", "jakov", "ante", "nikola", "slaven", "kim", "katarina",
    "mirjana",
}

CROATIAN_COMMON_WORDS: set[str] = {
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


# ---------------------------------------------------------------------------
# Canonical map: lowercased surface form → canonical display text
# ---------------------------------------------------------------------------

CANONICAL_MAP: dict[str, str] = {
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
    # Tesla (car/company)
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
    # Canonical full names (surname → full name)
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
# Synonym groups: lowercased surface form → canonical display text
# ---------------------------------------------------------------------------

SYNONYM_MAP: dict[str, str] = {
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


# ---------------------------------------------------------------------------
# Type-override seeds for location-form generation
# ---------------------------------------------------------------------------

_LOCATION_TYPE_SEEDS: list[tuple[str, str]] = [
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


def _generate_case_forms(base: str, gender: str) -> list[str]:
    lower = base.lower()
    forms = [lower]
    if gender == "m":
        forms += [lower + s for s in ("a", "u", "om", "e", "i")]
    elif gender == "f_a":
        stem = lower[:-1]
        forms += [stem + s for s in ("e", "i", "u", "om")]
    elif gender == "f_ija":
        stem = lower[:-3]
        forms += [stem + s for s in ("ije", "iji", "iju", "ijom")]
    elif gender == "n":
        stem = lower[:-1]
        forms += [stem + s for s in ("a", "u", "om")]
    return forms


# ---------------------------------------------------------------------------
# Entity-type overrides: lowercased surface form → canonical entity type
# ---------------------------------------------------------------------------

TYPE_OVERRIDE_MAP: dict[str, str] = {
    # Manually specified overrides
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
    # Hormuz + Gaza forms not covered by the location generator
    "hormuz": "LOC",
    "hormuški": "LOC",
    "hormuškim": "LOC",
    "hormušk": "LOC",
    "gaza": "LOC",
    "gaze": "LOC",
    "gazi": "LOC",
}

for _base, _gender in _LOCATION_TYPE_SEEDS:
    for _form in _generate_case_forms(_base, _gender):
        TYPE_OVERRIDE_MAP.setdefault(_form, "LOC")
