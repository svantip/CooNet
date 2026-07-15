"""Croatian dictionary lookup for entity quality scoring.

A single-token entity whose lowercased form is a valid Croatian word is a
*suspect*: it may be a common noun the NER model misclassified as an entity
(``bog``, ``vaga``, ``sport``). This is **not** a junk verdict on its own —
Croatian proper nouns routinely coincide with common words (``dinamo``,
``vlada``, ``hajduk``, and every country name, which is an adjective:
``hrvatska``, ``njemačka``). The flag only *gates* the headline test in the
``entity_canonical`` view: a dictionary-word ORG survives iff it appears in
headlines, so real orgs are kept and word-junk is dropped.

The dictionary is the LibreOffice ``hr_HR`` hunspell dictionary, read through
the pure-Python :mod:`spylls` implementation (no system libraries required).
"""

import logging
from pathlib import Path

from spylls.hunspell import Dictionary

logger = logging.getLogger("scraper.dictionary")

# Vendored LibreOffice hr_HR hunspell dictionary (hr_HR.dic + hr_HR.aff).
_DICT_PATH = Path(__file__).parent / "dictionaries" / "hr_HR"

# Lazy-loaded spylls dictionary (loading + aff parsing is not free).
_dictionary: Dictionary | None = None


def _get_dictionary() -> Dictionary:
    global _dictionary
    if _dictionary is None:
        _dictionary = Dictionary.from_files(str(_DICT_PATH))
        logger.info("Loaded Croatian hunspell dictionary: %s", _DICT_PATH)
    return _dictionary


def is_dictionary_word(text: str) -> bool:
    """Return True if ``text`` is a single token that is a valid Croatian word.

    The lookup runs on the lowercased form, so proper nouns written only with a
    capital (``Zagreb`` → ``zagreb``) are *not* matched, while genuine common
    words valid in lowercase (``bog``, ``vaga``) are. Multi-word entities are
    never dictionary words and short-circuit to False.
    """
    token = text.strip()
    if not token or " " in token:
        return False
    return _get_dictionary().lookup(token.lower())
