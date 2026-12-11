"""The rare-word check: an answer must hold every rare word of the question.

The re-ranker rewards a passage that is on the right topic, even when the question names a drug
the book never mentions ("What is the dose of edoxaban for pulmonary embolism?" gets the
anticoagulant page). A rare word of the question is usually the thing being asked about, so when
the best passage lacks one, the answer would be about something else and the app says "I don't
know" instead.

A word is "rare" when it appears in at most `rare_chunks` chunks of the book; "uncommon" is a
looser limit that only counts when two such words are missing together. Words are compared
by their first letters, so plural and other endings do not matter. A word that is common in the
book is never checked, because the passage can answer without repeating it.
"""

import re
from collections import Counter
from collections.abc import Iterable

import chromadb

WORD = re.compile(r"[a-z]{5,}")  # words of 5 letters or more; shorter ones are never checked
STEM_LENGTH = 5
CONTRACTION = re.compile(r"\b[a-z]+n['\u2019]t\b")  # "doesn't" must not leave a fake word "doesn"
# "generic (Brand)": how the online planner writes a drug's generic name next to its brand name.
GENERIC_WITH_BRAND = re.compile(r"([A-Za-z][A-Za-z-]{4,})\s*\(\s*([A-Za-z][A-Za-z-]{4,})\s*\)")

# The number of chunks each word stem appears in, kept per collection so the book is read once.
_counts: dict[tuple[str, int], Counter[str]] = {}


def stems(text: str) -> set[str]:
    """The first 5 letters of each word of 5 or more letters, lowercased."""
    return {word[:STEM_LENGTH] for word in WORD.findall(text.lower())}


def chunk_counts(collection: chromadb.Collection) -> Counter[str]:
    """For each word stem, how many stored chunks contain it (counted once, then remembered)."""
    key = (collection.name, collection.count())
    if key not in _counts:
        counts: Counter[str] = Counter()
        for document in collection.get(include=["documents"])["documents"] or []:
            counts.update(stems(document))
        _counts[key] = counts
    return _counts[key]


def clear_counts() -> None:
    _counts.clear()


def with_brands_of_found_generics(passage: str, queries: Iterable[str]) -> str:
    """The passage text, plus each brand name whose generic name (as the planner wrote it) is in it.

    The online planner turns "Does Eylea treat ...?" into "aflibercept (Eylea) ...". A brand name
    the book never prints is then covered only when its generic name is in the passages the answer
    used. If the generic is missing too, the book has nothing on that drug and the brand word stays
    missing, so `missing_rare_words` still catches it.
    """
    have = stems(passage)
    brands = [
        brand
        for query in queries
        for generic, brand in GENERIC_WITH_BRAND.findall(query)
        if generic.lower()[:STEM_LENGTH] in have
    ]
    return " ".join([passage, *brands])


MAX_NAME_NOTES = 3


def book_names_for(question: str, queries: Iterable[str], passage: str) -> list[tuple[str, str]]:
    """(name asked, name the book uses) for a brand name the question used and the passage does not.

    The planner writes "linezolid (Zyvox)". The pair is returned only when both halves can be
    checked, so nothing the model invented can reach the screen: the brand word is in the
    question as typed, the brand word is not in the passage, and the generic word is in it.
    """
    asked = question.lower()
    text = passage.lower()
    pairs: dict[str, tuple[str, str]] = {}
    for query in queries:
        for generic, brand in GENERIC_WITH_BRAND.findall(query):
            key = brand.lower()
            if key in pairs or not re.search(rf"\b{re.escape(key)}\b", asked):
                continue
            if re.search(rf"\b{re.escape(key)}\b", text):
                continue  # the book prints the name itself: nothing to explain
            if re.search(rf"\b{re.escape(generic.lower())}\b", text):
                pairs[key] = (brand, generic)
    return list(pairs.values())[:MAX_NAME_NOTES]


def missing_rare_words(
    question: str,
    passage: str,
    counts: Counter[str],
    rare_chunks: int,
    uncommon_chunks: int = -1,
) -> list[str]:
    """The question words that make the passage a likely wrong answer, or [] when it is fine.

    Two rules, both about question words the passage does not contain:
    - a rare word (in at most `rare_chunks` chunks of the book) is enough on its own;
    - two uncommon words (in at most `uncommon_chunks` chunks) together are enough. One missing
      uncommon word is often only a different way of saying the same thing, but two together
      ("nasal spray" against a page on injections) mean the passage is about something else.
    """
    have = stems(passage)
    missing = {}
    for word in WORD.findall(CONTRACTION.sub(" ", question.lower())):
        stem = word[:STEM_LENGTH]
        if stem not in have:
            missing[stem] = word
    rare = [word for stem, word in missing.items() if counts[stem] <= rare_chunks]
    if rare:
        return rare
    uncommon = [word for stem, word in missing.items() if counts[stem] <= uncommon_chunks]
    return uncommon if len(uncommon) >= 2 else []
