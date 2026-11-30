"""Read-only trial: keyword search (BM25) merged with the vector search.

Uses the live index of the chosen scope (labels on) for the vector side, so nothing is rebuilt.
BM25 runs over every chunk's label + text, written here with numpy (no new library). The two
ranked lists (top 30 each) are merged by reciprocal rank fusion, the top 5 of the merge go to the
current re-ranker, and the best score is the answer, exactly as the app does with the vector
top 5.

Variants:
  vector      today: vector top 5, re-ranked (control; must match the real eval)
  bm25        BM25 top 5 alone, re-ranked
  rrf         vector + BM25 merged, top 5 re-ranked
  rrf+vec5    the vector top 5 plus any BM25 top-2 chunk not already in it, re-ranked (up to 7)

Run: .venv/bin/python spike/hybrid_trial.py [slice|full]
"""

import dataclasses
import math
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
SCOPE = sys.argv[1] if len(sys.argv) > 1 else "slice"
os.environ["CLINIC_SCOPE"] = SCOPE

import chromadb
from chromadb.config import Settings as ChromaSettings
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

from app.config import load_settings, pdf_sha256
from app.eval import (
    ANSWER_CATEGORIES,
    OFFBOOK_PATH,
    QUESTIONS_PATH,
    for_scope,
    hit_is_right,
    load_offbook,
    load_questions,
)
from app.policy import OK, check_question
from app.rerank import load_reranker, rerank
from app.search import hit_from_row, open_collection, search

K1, B = 1.5, 0.75
RRF_K = 60
LIST_DEPTH = 30
WORD = re.compile(r"[a-z0-9]+")
STOP = frozenset(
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


def tokens(text):
    return [w for w in WORD.findall(text.lower()) if w not in STOP]


class Bm25:
    def __init__(self, docs):
        self.size = len(docs)
        self.postings = defaultdict(list)
        lengths = np.zeros(self.size)
        for index, doc in enumerate(docs):
            words = tokens(doc)
            lengths[index] = len(words)
            counts = defaultdict(int)
            for word in words:
                counts[word] += 1
            for word, count in counts.items():
                self.postings[word].append((index, count))
        self.lengths = lengths
        self.average = lengths.mean()

    def scores(self, query):
        total = np.zeros(self.size)
        for word in set(tokens(query)):
            posting = self.postings.get(word)
            if not posting:
                continue
            idf = math.log(1 + (self.size - len(posting) + 0.5) / (len(posting) + 0.5))
            for index, count in posting:
                norm = K1 * (1 - B + B * self.lengths[index] / self.average)
                total[index] += idf * count * (K1 + 1) / (count + norm)
        return total

    def top(self, query, depth):
        scores = self.scores(query)
        order = np.argsort(-scores)[:depth]
        return [int(i) for i in order if scores[i] > 0]


def fuse(*ranked_lists):
    fused = defaultdict(float)
    for ranked in ranked_lists:
        for rank, key in enumerate(ranked):
            fused[key] += 1 / (RRF_K + rank + 1)
    return [key for key, _ in sorted(fused.items(), key=lambda item: -item[1])]


def main():
    settings = dataclasses.replace(load_settings(), scope=SCOPE)
    client = chromadb.PersistentClient(
        path=str(settings.chroma_dir), settings=ChromaSettings(anonymized_telemetry=False)
    )
    collection = open_collection(
        settings, pdf_sha256(settings.pdf_path), client, DefaultEmbeddingFunction()
    )
    reranker = load_reranker(settings)
    got = collection.get(include=["documents", "metadatas"])
    ids, docs, metas = got["ids"], got["documents"], got["metadatas"]
    position = {chunk_id: i for i, chunk_id in enumerate(ids)}
    bm25 = Bm25([m.get("context", "") + d for d, m in zip(docs, metas, strict=True)])

    def hit(index):
        return hit_from_row(ids[index], docs[index], metas[index], 0.0)

    scoped = [for_scope(q, SCOPE) for q in load_questions(QUESTIONS_PATH)]
    scoped = [q for q in scoped if q is not None and check_question(q.question).kind == OK]
    answerable = [q for q in scoped if q.category in ANSWER_CATEGORIES]
    others = [(q.id, q.question) for q in scoped if q.category == "unanswerable"]
    others += [(i, t) for i, t in load_offbook(OFFBOOK_PATH) if check_question(t).kind == OK]

    def candidates(variant, text):
        vector = [position[h.id] for h in search(collection, text, LIST_DEPTH)]
        keyword = bm25.top(text, LIST_DEPTH)
        if variant == "vector":
            return vector[:5]
        if variant == "bm25":
            return keyword[:5]
        if variant == "rrf":
            return fuse(vector, keyword)[:5]
        extra = [i for i in keyword[:2] if i not in vector[:5]]
        return vector[:5] + extra

    n = len(answerable)
    print(f"{SCOPE}: {len(ids)} chunks; {n} answerable, {len(others)} unanswerable/off-book")
    print(
        f"{'variant':<10}{'strict':>8}{'page only':>11}{'blind':>7}{'in set':>8}"
        f"{'false@1.75':>12}{'top unans.':>12}{'min right':>11}"
    )
    details = []
    for variant in ("vector", "bm25", "rrf", "rrf+vec5"):
        strict = page_only = blind = in_set = 0
        wrong, right_scores = [], []
        for q in answerable:
            cands = [hit(i) for i in candidates(variant, q.question)]
            in_set += any(hit_is_right(q, h) for h in cands)
            ranked = rerank(reranker, q.question, cands) if cands else []
            top = ranked[0] if ranked else None
            ok = top is not None and hit_is_right(q, top)
            strict += ok
            blind += ok and q.blind
            page_only += top is not None and top.pdf_index + 1 in q.expected_pages
            if ok:
                right_scores.append(top.score)
            else:
                wrong.append(q.id)
        other = {}
        for ident, text in others:
            cands = [hit(i) for i in candidates(variant, text)]
            ranked = rerank(reranker, text, cands) if cands else []
            other[ident] = ranked[0].score if ranked else float("-inf")
        false = [i for i, s in other.items() if s >= 1.75]
        details.append((variant, wrong, false))
        print(
            f"{variant:<10}{strict:>5}/{n:<2}{page_only:>8}/{n:<2}{blind:>4}/5{in_set:>5}/{n:<2}"
            f"{len(false):>12}{max(other.values()):>12.2f}{min(right_scores):>11.2f}"
        )
    for variant, wrong, false in details:
        print(f"{variant}: wrong {wrong}; false {false}")


if __name__ == "__main__":
    main()
