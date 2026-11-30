"""Abbreviation expansion: "DKA" in a question is also searched as "diabetic ketoacidosis".

The book spells most terms out and gives the abbreviation once in brackets: "diabetic
ketoacidosis (DKA)". The search models treat "DKA" as an unrelated token, so a question that uses
only the abbreviation can miss the right passage. This module finds those definitions in the
stored text, keeps each abbreviation that always means the same thing, and adds the full term to
the text that is searched. The question as typed is still what the rare-word check and the model
see, and the quote is always the stored chunk.

A definition is accepted only when the letters of the abbreviation are the initials of the words
just before the bracket (small words such as "of" and "and" may be skipped), so a bracket like
"(see p. 1018)" or "(ABG)" after unrelated words is ignored.
"""

import re
from collections import defaultdict

import chromadb

# "Full Term (ABBR)": 2 to 6 capitals, optionally with a lowercase letter or digit or an s at the end.
DEFINITION = re.compile(r"\(([A-Z][A-Za-z0-9]{1,5}s?)(?=[)—-])")
SMALL_WORDS = frozenset({"of", "and", "the", "in", "to", "for", "with", "on", "a", "an", "by"})
WORD_BEFORE = re.compile(r"[A-Za-z][A-Za-z-]*")
MAX_WORDS_BACK = 8
MIN_TERM_WORDS = 2

_maps: dict[tuple[str, int], dict[str, str]] = {}


def spells(words: list[str], letters: list[str]) -> bool:
    """True when the abbreviation's letters can be taken in order from the words.

    Every word that is not a small word must give its first letter; it may also give later
    letters from inside it ("ketoacidosis" gives k and a to "DKA"). The first word must give
    the first letter. Tried with every choice, so "myocardial infarction" gives m, then i.
    """

    def walk(index: int, position: int) -> bool:
        if index == len(words):
            return position == len(letters)
        word = words[index].lower().replace("-", "")
        if word in SMALL_WORDS and index > 0:
            return walk(index + 1, position)
        if position >= len(letters) or word[:1] != letters[position]:
            return False
        later = word[1:]
        taken = position + 1
        if walk(index + 1, taken):
            return True
        for char in later:  # a later letter of the same word: take the next letter from it
            if taken < len(letters) and char == letters[taken]:
                taken += 1
                if walk(index + 1, taken):
                    return True
        return False

    return walk(0, 0)


def term_before(text: str, abbreviation: str) -> str | None:
    """The shortest run of words before the bracket that spells the abbreviation, or None."""
    letters = [c for c in abbreviation.lower() if c.isalpha()]
    words = WORD_BEFORE.findall(text)[-MAX_WORDS_BACK:]
    for size in range(1, len(words) + 1):
        run = words[-size:]
        if run[0].lower() in SMALL_WORDS or not spells(run, letters):
            continue
        if len(run) < MIN_TERM_WORDS:  # "bisphosphonate (BP)" is a word with letters picked out
            continue
        return " ".join(run).lower()
    return None


def find_definitions(documents: list[str]) -> dict[str, str]:
    """abbreviation -> full term, for each abbreviation the book always spells out the same way."""
    seen: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for document in documents:
        for match in DEFINITION.finditer(document):
            term = term_before(document[: match.start()], match.group(1))
            if term:
                seen[match.group(1)][term] += 1
    return {abbr: next(iter(terms)) for abbr, terms in seen.items() if len(terms) == 1}


def definitions(collection: chromadb.Collection) -> dict[str, str]:
    """The abbreviation map of a collection, found once and remembered."""
    key = (collection.name, collection.count())
    if key not in _maps:
        _maps[key] = find_definitions(collection.get(include=["documents"])["documents"] or [])
    return _maps[key]


def clear_definitions() -> None:
    _maps.clear()


def expand_question(question: str, known: dict[str, str]) -> str:
    """The question with each known abbreviation replaced by its full term.

    "DKA insulin rate" becomes "diabetic ketoacidosis insulin rate". Appending the term instead
    watered the question down and found fewer right passages. An all-capitals token matches
    exactly; a lowercase token of 3 or more letters ("dka") matches too. A question with no
    known abbreviation comes back unchanged.
    """
    lower = {abbr.lower(): term for abbr, term in known.items() if len(abbr) >= 3}

    def spell(match: re.Match[str]) -> str:
        token = match.group(0)
        return known.get(token) or (lower.get(token) if token.islower() else None) or token

    return re.sub(r"[A-Za-z][A-Za-z0-9]*", spell, question)
