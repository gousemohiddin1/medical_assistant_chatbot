"""Keyword search (BM25) merged with the vector search.

The vector search finds passages that mean the same as the question, but it can miss a passage
that holds the question's exact words (a drug name, a number). BM25 is the classic word-matching
score: a word counts more when it is rare in the book and when it appears often in a short chunk.
The two ranked lists are merged by "reciprocal rank fusion": each chunk earns 1 / (60 + rank) from
every list it is in, and the chunks are sorted by the total. The best few go to the re-ranker,
which still decides the answer and the "I don't know" gate.

The index is built in memory from the stored chunks (label plus text) the first time it is needed,
so there is nothing more to build on disk. It is written with numpy (no new library).
"""

import math
import re
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

import chromadb
import numpy as np

from app.search import Hit, hit_from_row, search

K1 = 1.5  # how fast repeating a word stops adding to the score
B = 0.75  # how much a long chunk is marked down
RRF_K = 60
LIST_DEPTH = 30  # how many chunks each list contributes to the merge
WORD = re.compile(r"[a-z0-9]+")
# Question words that carry no meaning for matching.
STOP_WORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "can",
        "do",
        "does",
        "for",
        "from",
        "how",
        "in",
        "into",
        "is",
        "it",
        "its",
        "of",
        "on",
        "or",
        "that",
        "the",
        "their",
        "there",
        "these",
        "this",
        "to",
        "was",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
        "without",
        "you",
        "your",
        "should",
        "used",
        "use",
        "using",
        "often",
        "much",
        "many",
        "enough",
    ]
)
UNKNOWN_DISTANCE = 1.0  # a chunk found by keywords alone has no vector distance


def tokens(text: str) -> list[str]:
    return [word for word in WORD.findall(text.lower()) if word not in STOP_WORDS]


@dataclass
class KeywordIndex:
    ids: list[str]
    documents: list[str]
    metadatas: list[dict]
    postings: dict[str, list[tuple[int, int]]]  # word -> [(chunk number, times in chunk)]
    lengths: np.ndarray
    average: float

    def scores(self, question: str) -> np.ndarray:
        total = np.zeros(len(self.ids))
        for word in set(tokens(question)):
            posting = self.postings.get(word)
            if not posting:
                continue
            # idf: a word found in few chunks is worth more
            idf = math.log(1 + (len(self.ids) - len(posting) + 0.5) / (len(posting) + 0.5))
            for number, count in posting:
                norm = K1 * (1 - B + B * self.lengths[number] / self.average)
                total[number] += idf * count * (K1 + 1) / (count + norm)
        return total

    def top(self, question: str, depth: int) -> list[int]:
        """Chunk numbers of the best matches, best first; chunks with no matching word are left out."""
        scores = self.scores(question)
        order = np.argsort(-scores)[:depth]
        return [int(number) for number in order if scores[number] > 0]


def build_index(ids: list[str], documents: list[str], metadatas: list[dict]) -> KeywordIndex:
    postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
    lengths = np.zeros(len(ids))
    for number, (document, meta) in enumerate(zip(documents, metadatas, strict=True)):
        words = tokens(meta.get("context", "") + document)
        lengths[number] = len(words)
        counts: dict[str, int] = defaultdict(int)
        for word in words:
            counts[word] += 1
        for word, count in counts.items():
            postings[word].append((number, count))
    average = float(lengths.mean()) if len(ids) else 1.0
    return KeywordIndex(ids, documents, metadatas, dict(postings), lengths, average or 1.0)


# One index per collection, built once (the name and size tell a rebuilt collection apart).
_indexes: dict[tuple[str, int], KeywordIndex] = {}


def keyword_index(collection: chromadb.Collection) -> KeywordIndex:
    key = (collection.name, collection.count())
    if key not in _indexes:
        got = collection.get(include=["documents", "metadatas"])
        _indexes[key] = build_index(got["ids"], got["documents"] or [], got["metadatas"] or [])
    return _indexes[key]


def clear_indexes() -> None:
    _indexes.clear()


def fuse(*ranked_lists: list[str]) -> list[str]:
    """Merge ranked id lists: each id earns 1 / (RRF_K + rank) per list; highest total first."""
    fused: dict[str, float] = defaultdict(float)
    for ranked in ranked_lists:
        for rank, key in enumerate(ranked):
            fused[key] += 1 / (RRF_K + rank + 1)
    return sorted(fused, key=lambda key: -fused[key])


def hybrid_search(
    collection: chromadb.Collection,
    question: str,
    top_k: int,
    also: str | Sequence[str] | None = None,
) -> list[Hit]:
    """The `top_k` best chunks of the vector list and the keyword list merged.

    `also` contains alternate wordings (such as abbreviations spelled out). Each wording gets
    its own vector list and keyword list, and all are merged; this can add candidates and change
    the final top-k order under rank fusion.

    A chunk the vector search did not return has no real distance, so it carries
    UNKNOWN_DISTANCE; the re-ranker's score decides about it, never the distance.
    """
    index = keyword_index(collection)
    by_id: dict[str, Hit] = {}
    lists: list[list[str]] = []
    alternatives = [also] if isinstance(also, str) else list(also or [])
    for wording in dict.fromkeys([question, *alternatives]):
        vector_hits = search(collection, wording, LIST_DEPTH)
        by_id.update({hit.id: by_id.get(hit.id, hit) for hit in vector_hits})
        lists.append([hit.id for hit in vector_hits])
        numbers = index.top(wording, LIST_DEPTH) if vector_hits else []
        for number in numbers:
            chunk_id = index.ids[number]
            if chunk_id not in by_id:
                by_id[chunk_id] = hit_from_row(
                    chunk_id, index.documents[number], index.metadatas[number], UNKNOWN_DISTANCE
                )
        lists.append([index.ids[number] for number in numbers])
    return [by_id[chunk_id] for chunk_id in fuse(*lists)[:top_k]]
