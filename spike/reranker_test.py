"""Read-only test: the bge-reranker-base int8 model against the current re-ranker.

Same search (all-MiniLM-L6-v2), same questions, same judge as the eval. Only the scorer changes.
The new model's scores are on a different scale, so the 1.75 gate cannot be reused. For each
scorer and pool size this prints top-1, then the best score any unanswerable or off-book question
reaches, and how many right answers still score above it (the answers that survive a gate set
just above the highest unanswerable score). That gate is read off these same questions, so it is
optimistic; it shows whether the scores separate at all, not a final cutoff.

Run: .venv/bin/python spike/reranker_test.py --scope slice   (or --scope full)
"""

import argparse
import os
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import chromadb
import onnxruntime
from chromadb.config import Settings as ChromaSettings
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
from tokenizers import Tokenizer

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
from app.rerank import MAX_TOKENS, OnnxScorer, load_reranker, rerank
from app.search import open_collection, search

NEW_DIR = Path("data/models/bge-reranker-base-int8")
POOLS = (5, 10, 20)


def load_new_scorer() -> OnnxScorer:
    tokenizer = Tokenizer.from_file(str(NEW_DIR / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=MAX_TOKENS)
    tokenizer.enable_padding()
    session = onnxruntime.InferenceSession(
        str(NEW_DIR / "onnx" / "model_int8.onnx"), providers=["CPUExecutionProvider"]
    )
    return OnnxScorer(session, tokenizer)


def run(scorer, pool, answerable, others, collection):
    """Top-1 results, the best unanswerable score, and the median time of one answerable question."""
    right_scores, wrong_ids, ms, blind = [], [], [], [0, 0]
    for q in answerable:
        started = time.perf_counter()
        ranked = rerank(scorer, q.question, search(collection, q.question, pool))
        ms.append((time.perf_counter() - started) * 1000)
        ok = bool(ranked) and hit_is_right(q, ranked[0])
        blind[1] += q.blind
        blind[0] += q.blind and ok
        if ok:
            right_scores.append(ranked[0].score)
        else:
            wrong_ids.append(q.id)
    other_best = {}
    for ident, text in others:
        ranked = rerank(scorer, text, search(collection, text, pool))
        other_best[ident] = ranked[0].score if ranked else float("-inf")
    top_other = max(other_best.values())
    survive = sum(s > top_other for s in right_scores)
    return {
        "right": len(right_scores),
        "blind": f"{blind[0]}/{blind[1]}",
        "top_other": top_other,
        "top_other_id": max(other_best, key=other_best.get),
        "survive": survive,
        "min_right": min(right_scores) if right_scores else None,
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
    old = load_reranker(settings)
    if collection is None or old is None or not (NEW_DIR / "onnx" / "model_int8.onnx").exists():
        print("Need the index, the current re-ranker and the downloaded bge model.")
        return 2
    new = load_new_scorer()
    scoped = [for_scope(q, args.scope) for q in load_questions(QUESTIONS_PATH)]
    scoped = [q for q in scoped if q is not None and check_question(q.question).kind == OK]
    answerable = [q for q in scoped if q.category in ANSWER_CATEGORIES]
    others = [(q.id, q.question) for q in scoped if q.category == "unanswerable"]
    others += [(i, t) for i, t in load_offbook(OFFBOOK_PATH) if check_question(t).kind == OK]
    print(f"scope {args.scope}: {len(answerable)} answerable, {len(others)} unanswerable/off-book")
    print(
        f"{'scorer':<14}{'pool':>5}{'top-1':>9}{'blind':>7}{'top unans.':>12}"
        f"{'right above it':>16}{'median ms':>11}"
    )
    details = []
    for name, scorer in (("current", old), ("bge int8", new)):
        for pool in POOLS:
            r = run(scorer, pool, answerable, others, collection)
            details.append((name, pool, r))
            print(
                f"{name:<14}{pool:>5}{r['right']:>5}/{len(answerable):<3}{r['blind']:>7}"
                f"{r['top_other']:>12.2f}{r['survive']:>11}/{r['right']:<4}{r['median_ms']:>11.0f}"
            )
    for name, pool, r in details:
        print(f"{name} pool {pool}: wrong {r['wrong']}; highest unanswerable {r['top_other_id']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
