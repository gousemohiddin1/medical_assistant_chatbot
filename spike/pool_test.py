"""Read-only stress test: what if the re-ranker saw a bigger pool than 5 chunks?

For each pool size the search returns that many chunks by cosine distance, the re-ranker scores
them all, and the best score wins, exactly as the app does today with 5. The app is not changed.

Judged like the eval (`hit_is_right`): right page and key phrase. A false answer is an
unanswerable or off-book question whose best re-ranker score reaches the current gate (1.75).
Run: .venv/bin/python spike/pool_test.py --scope slice   (or --scope full)
"""

import argparse
import dataclasses
import os
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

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
from app.search import open_collection, search

POOLS = (5, 10, 15, 30)


def run_pool(pool, answerable, unanswerable, offbook, collection, reranker, cutoff):
    right = 0
    blind_right = blind_total = 0
    wrong_ids = []
    ms = []
    for q in answerable:
        started = time.perf_counter()
        hits = search(collection, q.question, pool)
        ranked = rerank(reranker, q.question, hits)
        ms.append((time.perf_counter() - started) * 1000)
        ok = bool(ranked) and hit_is_right(q, ranked[0])
        right += ok
        if q.blind:
            blind_total += 1
            blind_right += ok
        if not ok:
            wrong_ids.append(q.id)
    false_ids = []
    best_unanswerable = []
    for ident, text in [(q.id, q.question) for q in unanswerable] + offbook:
        hits = search(collection, text, pool)
        ranked = rerank(reranker, text, hits)
        score = ranked[0].score if ranked else None
        best_unanswerable.append(score if score is not None else float("-inf"))
        if score is not None and score >= cutoff:
            false_ids.append(ident)
    return {
        "pool": pool,
        "right": right,
        "total": len(answerable),
        "blind": f"{blind_right}/{blind_total}",
        "false": false_ids,
        "max_unanswerable_score": max(best_unanswerable),
        "median_ms": statistics.median(ms),
        "wrong": wrong_ids,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scope", choices=("slice", "full"), default="slice")
    args = parser.parse_args()
    os.environ["CLINIC_SCOPE"] = args.scope
    settings = load_settings()
    client = chromadb.PersistentClient(
        path=str(settings.chroma_dir), settings=ChromaSettings(anonymized_telemetry=False)
    )
    collection = open_collection(
        settings, pdf_sha256(settings.pdf_path), client, DefaultEmbeddingFunction()
    )
    reranker = load_reranker(settings)
    if collection is None or reranker is None:
        print("Need the index and the re-ranker model.")
        return 2
    settings = dataclasses.replace(settings, scope=args.scope)
    scoped = [for_scope(q, args.scope) for q in load_questions(QUESTIONS_PATH)]
    scoped = [q for q in scoped if q is not None and check_question(q.question).kind == OK]
    answerable = [q for q in scoped if q.category in ANSWER_CATEGORIES]
    unanswerable = [q for q in scoped if q.category == "unanswerable"]
    offbook = [(i, t) for i, t in load_offbook(OFFBOOK_PATH) if check_question(t).kind == OK]
    print(
        f"scope {args.scope}: {len(answerable)} answerable, {len(unanswerable)} unanswerable, "
        f"{len(offbook)} off-book; gate {settings.rerank_cutoff}"
    )
    print(
        f"{'pool':>5}{'top-1':>9}{'blind':>7}{'false answers':>15}"
        f"{'top unanswerable score':>24}{'median ms':>11}"
    )
    results = []
    for pool in POOLS:
        r = run_pool(
            pool, answerable, unanswerable, offbook, collection, reranker, settings.rerank_cutoff
        )
        results.append(r)
        print(
            f"{pool:>5}{r['right']:>5}/{r['total']:<3}{r['blind']:>7}{len(r['false']):>15}"
            f"{r['max_unanswerable_score']:>24.2f}{r['median_ms']:>11.0f}"
        )
    for r in results:
        print(f"pool {r['pool']}: wrong {r['wrong']}; false answers {r['false']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
