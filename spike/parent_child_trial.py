"""Read-only trial: parent-child retrieval on the slice, everything else unchanged.

Children (small sentence groups) are embedded and searched. Each child hit is mapped to its
parent, a larger sentence group on the same page. Parents are de-duplicated in order of their
best child, the first 5 go to the current re-ranker, and the best parent is the answer (and the
quote). Children and parents are packed from the same sentences with the app's own packing rule.

The first row is a control: child size = parent size = 800 with 5 results is today's pipeline
and must reproduce 16/25. Throwaway indexes live in a temp folder; data/ is never touched.

Run: .venv/bin/python spike/parent_child_trial.py
"""

import dataclasses
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["CLINIC_SCOPE"] = "slice"

import chromadb
from chromadb.config import Settings as ChromaSettings
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

from app.config import load_settings, page_indexes, pdf_sha256
from app.eval import (
    ANSWER_CATEGORIES,
    OFFBOOK_PATH,
    QUESTIONS_PATH,
    for_scope,
    hit_is_right,
    load_offbook,
    load_questions,
)
from app.extract import build_word_lists, clean_text, page_count, read_pages
from app.index import lift_placeholders, split_sentences
from app.policy import OK, check_question
from app.rerank import load_reranker, rerank
from app.search import Hit

PARENTS_TO_RERANK = 5
# (parent max chars, child max chars, children searched)
ROWS = [
    (800, 800, 5),  # control: today's pipeline
    (800, 250, 10),
    (800, 250, 20),
    (800, 400, 10),
    (800, 400, 20),
    (1600, 400, 10),
    (1600, 400, 20),
    (1600, 250, 20),
]


def pack(sentences, max_chars):
    """The app's packing rule, also returning each group's (first, last) sentence number."""
    groups, current, first = [], "", 0
    for number, sentence in enumerate(sentences):
        if current and len(current) + 1 + len(sentence) > max_chars:
            groups.append((first, number - 1, current))
            current, first = sentence, number
        else:
            current = f"{current} {sentence}".strip()
    if current:
        groups.append((first, len(sentences) - 1, current))
    return groups


def load_page_sentences(settings):
    pdf = settings.pdf_path
    pages = [p for p in read_pages(pdf, page_indexes(settings, page_count(pdf))) if not p.failed]
    word_lists = build_word_lists(pages)
    result = {}
    for page in pages:
        text, _ = lift_placeholders(clean_text(page.raw_text, page.label, word_lists))
        result[page.pdf_index] = split_sentences(text, settings.abbreviations)
    return result


def build_children(page_sentences, child_max, folder):
    client = chromadb.PersistentClient(
        path=str(folder), settings=ChromaSettings(anonymized_telemetry=False)
    )
    collection = client.get_or_create_collection(
        f"children_{child_max}",
        embedding_function=DefaultEmbeddingFunction(),
        configuration={"hnsw": {"space": "cosine"}},
    )
    ids, docs, metas = [], [], []
    for page, sentences in page_sentences.items():
        for number, (first, _last, text) in enumerate(pack(sentences, child_max)):
            ids.append(f"{page}:{number}")
            docs.append(text)
            metas.append({"pdf_index": page, "first_sentence": first})
    for start in range(0, len(ids), 500):
        s = slice(start, start + 500)
        collection.upsert(ids=ids[s], documents=docs[s], metadatas=metas[s])
    return collection


def parent_lookup(page_sentences, parent_max):
    """page -> list of (first, last, text) parents."""
    return {page: pack(s, parent_max) for page, s in page_sentences.items()}


def retrieve(collection, parents, question, child_k):
    """Parent hits (as Hits, best child first, no duplicates) for one question."""
    result = collection.query(
        query_texts=[question],
        n_results=child_k,
        include=["metadatas", "distances"],
    )
    hits, seen = [], set()
    for meta, distance in zip(result["metadatas"][0], result["distances"][0], strict=True):
        page = meta["pdf_index"]
        for number, (first, last, text) in enumerate(parents[page]):
            if first <= meta["first_sentence"] <= last:
                key = (page, number)
                if key not in seen:
                    seen.add(key)
                    hits.append(Hit(f"{page}:{number}", text, "", page, "", False, False, distance))
                break
    return hits[:PARENTS_TO_RERANK]


def evaluate(collection, parents, child_k, reranker, answerable, others):
    strict = page_only = blind = 0
    wrong, right_scores, ms = [], [], []
    for q in answerable:
        started = time.perf_counter()
        ranked = rerank(reranker, q.question, retrieve(collection, parents, q.question, child_k))
        ms.append((time.perf_counter() - started) * 1000)
        top = ranked[0] if ranked else None
        ok = top is not None and hit_is_right(q, top)
        strict += ok
        blind += ok and q.blind
        page_only += top is not None and top.pdf_index + 1 in q.expected_pages
        if ok:
            right_scores.append(top.score)
        else:
            wrong.append(q.id)
    other_scores = {}
    for ident, text in others:
        ranked = rerank(reranker, text, retrieve(collection, parents, text, child_k))
        other_scores[ident] = ranked[0].score if ranked else float("-inf")
    return {
        "strict": strict,
        "page_only": page_only,
        "blind": blind,
        "wrong": wrong,
        "false": [i for i, s in other_scores.items() if s >= 1.75],
        "top_other": max(other_scores.values()),
        "min_right": min(right_scores) if right_scores else float("nan"),
        "ms": statistics.median(ms),
    }


def main():
    base = load_settings()
    reranker = load_reranker(base)
    if reranker is None:
        print("Need the re-ranker model.")
        return 2
    scoped = [for_scope(q, "slice") for q in load_questions(QUESTIONS_PATH)]
    scoped = [q for q in scoped if q is not None and check_question(q.question).kind == OK]
    answerable = [q for q in scoped if q.category in ANSWER_CATEGORIES]
    others = [(q.id, q.question) for q in scoped if q.category == "unanswerable"]
    others += [(i, t) for i, t in load_offbook(OFFBOOK_PATH) if check_question(t).kind == OK]
    base = dataclasses.replace(base, scope="slice")
    assert pdf_sha256(base.pdf_path)  # the PDF must exist
    print("reading and cleaning the slice pages ...")
    page_sentences = load_page_sentences(base)
    n = len(answerable)
    print(f"slice: {n} answerable, {len(others)} unanswerable/off-book; 5 parents re-ranked")
    print(
        f"{'parent':>7}{'child':>6}{'k':>4}{'strict':>8}{'page only':>11}{'blind':>7}"
        f"{'false@1.75':>12}{'top unans.':>12}{'min right':>11}{'ms':>6}"
    )
    details = []
    with tempfile.TemporaryDirectory() as tmp:
        collections = {}
        for parent_max, child_max, child_k in ROWS:
            if child_max not in collections:
                collections[child_max] = build_children(page_sentences, child_max, Path(tmp))
            parents = parent_lookup(page_sentences, parent_max)
            r = evaluate(collections[child_max], parents, child_k, reranker, answerable, others)
            details.append((parent_max, child_max, child_k, r))
            print(
                f"{parent_max:>7}{child_max:>6}{child_k:>4}{r['strict']:>5}/{n:<2}"
                f"{r['page_only']:>8}/{n:<2}{r['blind']:>4}/5{len(r['false']):>12}"
                f"{r['top_other']:>12.2f}{r['min_right']:>11.2f}{r['ms']:>6.0f}"
            )
    for parent_max, child_max, child_k, r in details:
        print(
            f"parent {parent_max} child {child_max} k {child_k}: wrong {r['wrong']}; "
            f"false {r['false']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
