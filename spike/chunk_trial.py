"""Read-only trial: smaller chunks on the slice, everything else unchanged.

For each maximum chunk size this builds a throwaway index (its own Chroma folder and page cache
in a temporary directory, so data/chroma and data/cache are never touched), runs the questions
through search plus the current re-ranker (pool 5) and prints the numbers the eval would.
800 is today's setting; it is rebuilt here too, as a check that the trial reproduces 16/25.

"strict" is the eval's test (right page and key phrase in the chunk). "page only" ignores the key
phrase, because a smaller chunk can cut the phrase off from its page without being a worse answer.

Run: .venv/bin/python spike/chunk_trial.py [--sizes 800 400 300 250] [--keep DIR]
"""

import argparse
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
from app.index import index_pdf
from app.policy import OK, check_question
from app.rerank import load_reranker, rerank
from app.search import open_collection, search

MIN_SHARE = 0.625  # today's 500 / 800


def build(settings, folder):
    client = chromadb.PersistentClient(
        path=str(folder / "chroma"), settings=ChromaSettings(anonymized_telemetry=False)
    )
    embedder = DefaultEmbeddingFunction()
    started = time.perf_counter()
    report = index_pdf(settings, client, embedder, rebuild=True)
    seconds = time.perf_counter() - started
    collection = open_collection(settings, pdf_sha256(settings.pdf_path), client, embedder)
    return collection, report.chunks_written, seconds


def evaluate(collection, reranker, answerable, others, pool=5):
    strict, page_only, blind, wrong, scores, ms = 0, 0, 0, [], [], []
    for q in answerable:
        started = time.perf_counter()
        ranked = rerank(reranker, q.question, search(collection, q.question, pool))
        ms.append((time.perf_counter() - started) * 1000)
        top = ranked[0] if ranked else None
        ok = top is not None and hit_is_right(q, top)
        strict += ok
        blind += ok and q.blind
        page_only += top is not None and top.pdf_index + 1 in q.expected_pages
        if ok:
            scores.append(top.score)
        else:
            wrong.append(q.id)
    other_scores = {}
    for ident, text in others:
        ranked = rerank(reranker, text, search(collection, text, pool))
        other_scores[ident] = ranked[0].score if ranked else float("-inf")
    return {
        "strict": strict,
        "page_only": page_only,
        "blind": blind,
        "wrong": wrong,
        "min_right": min(scores) if scores else None,
        "top_other": max(other_scores.values()),
        "false_at_gate": [i for i, s in other_scores.items() if s >= 1.75],
        "median_ms": statistics.median(ms),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sizes", type=int, nargs="+", default=[800, 400, 300, 250])
    parser.add_argument("--keep", type=Path, help="build under this folder instead of a temp one")
    args = parser.parse_args()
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
    print(f"slice: {len(answerable)} answerable, {len(others)} unanswerable/off-book; pool 5")
    header = (
        f"{'max':>5}{'chunks':>8}{'build s':>9}{'strict':>8}{'page only':>11}{'blind':>7}"
        f"{'false@1.75':>12}{'top unans.':>12}{'min right':>11}{'ms':>6}"
    )
    print(header)
    details = []
    with tempfile.TemporaryDirectory() as tmp:
        root = args.keep or Path(tmp)
        for size in args.sizes:
            folder = root / f"max{size}"
            settings = dataclasses.replace(
                base,
                chunk_max_chars=size,
                chunk_min_chars=int(size * MIN_SHARE),
                chroma_dir=folder / "chroma",
                cache_dir=folder / "cache",
            )
            collection, chunks, seconds = build(settings, folder)
            r = evaluate(collection, reranker, answerable, others)
            details.append((size, r))
            print(
                f"{size:>5}{chunks:>8}{seconds:>9.0f}{r['strict']:>5}/{len(answerable):<2}"
                f"{r['page_only']:>8}/{len(answerable):<2}{r['blind']:>4}/5"
                f"{len(r['false_at_gate']):>12}{r['top_other']:>12.2f}{r['min_right']:>11.2f}"
                f"{r['median_ms']:>6.0f}"
            )
    for size, r in details:
        print(f"max {size}: wrong {r['wrong']}; false at gate {r['false_at_gate']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
