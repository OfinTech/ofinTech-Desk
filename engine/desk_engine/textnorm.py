"""One way of writing a word, so that a keyword search finds it however the text was typed.

Arabic writes the same word in more than one way: the forms of alef (أ إ آ ا), alef maqsura and yeh (ى ي), teh
marbuta and heh (ة ه), a tatweel that may or may not be drawn, and digits written Arabic-Indic (٠١٢٣) or ASCII. A
word may also carry the article (ال) or one of the one-letter particles joined to its front (و ف ب ل ك). FTS5's
``unicode61`` tokenizer knows none of that, so to it each of those is a different word, and in Arabic the keyword half
of the search then finds a passage only when it was typed exactly as it was asked for (issue #105).

``fold`` writes a text in one form. ``index_text`` is what the full-text index holds: every word folded, followed by
the forms it may have been written with, so a passage written «بالفاتورة» is found by a search for «فاتورة». The query
asks for the word and its article (``query_forms``), so the two always agree on what the word is: the index
carries the shortened forms, and the query does not add noise of its own.

A particle is taken off only when at least three letters are left, because و ف ب ل ك are also the first letters of
ordinary words (بنك، وصل، فرع، كشف): «بنك» keeps its ب, and a search for «وصل» cannot reach a passage that says «صلة».
A word is never replaced by its shortened form: both go into the index, so «لجنة» is still found as it was written.

The cost is index size: on Arabic prose the index holds about half again as many words as the text does, and
tests/test_arabic_keyword_search.py holds that figure on every build.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

PARTICLES = "وفبلك"     # the one-letter particles that join the front of a word: و، ف، ب، ل، ك
ARTICLE = "ال"
LEAST_LEFT = 3          # letters that must remain before a particle or the article is taken off

# What survives NFKD and the removal of every combining mark. The hamza of أ إ آ and the wasla of ٱ are combining
# marks, so all four forms of alef are already one; these three are not, and tatweel is drawn in the middle of a word.
_FOLD = str.maketrans({"ى": "ي", "ة": "ه", "ـ": None})
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_FIGURE_MARKS = str.maketrans(
    {
        "٫": ".",  # decimal
        "٬": ",",  # thousands
    }
)
_WORD = re.compile(r"\w+")


def fold(text: Any) -> str:
    """Lower case, no diacritics or tatweel, one form of alef, yeh and teh marbuta, ASCII digits, single spaces."""
    s = unicodedata.normalize("NFKD", str(text or "").lower())
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return " ".join(s.translate(_FOLD).translate(_DIGITS).split())


def western_figures(text: str) -> str:
    """Arabic-Indic and Persian digits and their separators in ASCII, one character for one: no position moves."""
    return text.translate(_DIGITS).translate(_FIGURE_MARKS)


def _article_off(w: str) -> str:
    """The word without its article, ال or لل: الفاتورة → فاتورة, للشركة → شركة. No particle is taken off."""
    for article in (ARTICLE, "لل"):
        if w.startswith(article):
            return w[len(article):]
    return w


def _shortened(w: str) -> str:
    """The word without its article and the particles joined to it: وبالفاتورة → فاتورة, وللشركة → شركة.

    The article is written ال, or لل when the ل particle has taken its alef (للفاتورة), and up to two particles may
    stand in front of it. A word with no article loses one particle, which is all it can carry."""
    for article in (ARTICLE, "لل"):
        for lead in range(3):
            if w[lead:].startswith(article):
                return w[lead + len(article):]
    return w[1:] if w[0] in PARTICLES else w


def forms(word: Any) -> list[str]:
    """The word folded, then with one joined particle and with the article taken off, where three letters remain."""
    w = fold(word)
    if not w:
        return []
    out = [w]
    if w[0] in PARTICLES and len(w) - 1 >= LEAST_LEFT:
        out.append(w[1:])
    bare = _shortened(w)
    if len(bare) >= LEAST_LEFT:
        out.append(bare)
    return list(dict.fromkeys(out))   # the same form twice in one text would only be indexed twice


def query_forms(word: Any) -> list[str]:
    """What a query asks for: the word folded, and with its article taken off.

    The particle stays on this side. Stripping it here too would make «لجنة» reach a passage that says «جنة» and
    «كتاب» reach «تاب»; the index keeps the shortened forms, so a query for the bare word still finds a passage
    written with the article or a particle."""
    w = fold(word)
    if not w:
        return []
    out = [w]
    bare = _article_off(w)
    if len(bare) >= LEAST_LEFT:
        out.append(bare)
    return list(dict.fromkeys(out))


def index_text(text: Any) -> str:
    """What the full-text index holds: every word of the text with the forms it may have been written with."""
    return " ".join(" ".join(forms(w)) for w in _WORD.findall(fold(text)))


def _marked(body: str, spans: list[tuple[int, int]], wanted: set[str], start: int, end: int) -> str:
    """``body`` between start and end, with every word a query asked for in « »."""
    out: list[str] = []
    cut = start
    for a, b in spans:
        if a < start or b > end:
            continue
        out.append(body[cut:a])
        word = body[a:b]
        out.append(f"«{word}»" if wanted & set(forms(word)) else word)
        cut = b
    out.append(body[cut:end])
    return "".join(out)


def snippet(text: Any, terms: list[str], words: int = 24) -> str:
    """The words around the first match, the match in « », and « … » where the passage was cut.

    A message short enough to be read whole comes back whole: a figure somebody wrote in it is then in the result
    they are shown, and the Desk does not tell them to check a figure it cut out of its own answer. The words are
    taken from the text as it was written, not from the index, which holds the folded form (see ``index_text``)."""
    body = str(text or "")
    spans = [(m.start(), m.end()) for m in _WORD.finditer(body)]
    if not spans:
        return body[:200]
    wanted = set(terms)
    if len(body) <= 600:
        return _marked(body, spans, wanted, 0, len(body))
    at = next((i for i, (a, b) in enumerate(spans) if wanted & set(forms(body[a:b]))), 0)
    first = max(0, at - 10)
    last = min(len(spans), first + words)
    start, end = spans[first][0], spans[last - 1][1]
    return (" … " if start else "") + _marked(body, spans, wanted, start, end) + (" … " if end < len(body) else "")
