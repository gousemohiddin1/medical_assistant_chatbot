"""Trial (d): re-rank a pool of 10 chunks instead of 5. TUNE only (tests/questions.json).

Local pipeline only (hybrid search, re-ranker, rare-word check; no model, nothing leaves the
machine), full book, live index. Same questions, same index; only Settings.top_k changes.
Run: .venv/bin/python spike/pool10_trial.py
"""

import dataclasses
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["CLINIC_SCOPE"] = "full"
os.environ["CLINIC_SELECTOR"] = "local"
os.environ["CLINIC_QUERY_REWRITE"] = "0"

import chromadb
from chromadb.config import Settings as ChromaSettings
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

from app.config import cache_path, load_settings, pdf_sha256
from app.eval import QUESTIONS_PATH, load_questions, run_eval, summarize
from app.extract import load_cache
from app.rerank import load_reranker
from app.search import open_collection

live = load_settings()
client = chromadb.PersistentClient(
    path=str(live.chroma_dir), settings=ChromaSettings(anonymized_telemetry=False)
)
collection = open_collection(live, pdf_sha256(live.pdf_path), client, DefaultEmbeddingFunction())
reranker = load_reranker(live)
questions = load_questions(QUESTIONS_PATH)
raw = load_cache(cache_path(live))
runs = {}
for pool in (5, 10):
    s = dataclasses.replace(live, top_k=pool, log_path=live.log_path.with_name("eval.jsonl"))
    results, skipped = run_eval(questions, collection, s, raw, reranker)
    runs[pool] = ({r.id: r for r in results}, summarize(results, skipped))
for pool, (_, s) in runs.items():
    print(
        f"pool {pool:<3} top-1 {s.top1_passed}/{s.top1_total}  false answers {s.false_answers}  "
        f"false refusals {s.false_refusals}  shown {s.shown_right}  hit@pool page {s.page_hit5} "
        f"passage {s.passage_hit5}  blind {s.blind_passed}/{s.blind_total}  "
        f"quotes equal {s.quotes_equal}/{s.quotes_checked}"
    )
a, b = runs[5][0], runs[10][0]
for qid in a:
    if (a[qid].passed, a[qid].status, a[qid].cited_page) != (
        b[qid].passed,
        b[qid].status,
        b[qid].cited_page,
    ):
        print(
            f"  {qid}: pool5 {'pass' if a[qid].passed else 'FAIL'} ({a[qid].status}, p{a[qid].cited_page})"
            f" -> pool10 {'pass' if b[qid].passed else 'FAIL'} ({b[qid].status}, p{b[qid].cited_page})"
            f" {b[qid].reason if not b[qid].passed else ''}"
        )
