"""Trial (a): headings with a line of other names ("Hemorrhoids" / "(Piles)") count as headings.

TUNE only (tests/questions.json). Builds a throwaway full-book index in a temp folder with the
fixed `find_headings`, then scores the same questions on it and on the live index (the baseline),
local pipeline only (no model, nothing leaves the machine). data/ is not touched.
Run: .venv/bin/python spike/heading_alias_trial.py   (about 6 minutes)
"""

import dataclasses
import os
import sys
import tempfile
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
from app.index import index_pdf
from app.rerank import load_reranker
from app.search import open_collection

embedder = DefaultEmbeddingFunction()
live = load_settings()
reranker = load_reranker(live)
questions = load_questions(QUESTIONS_PATH)


def score(settings, client):
    eval_settings = dataclasses.replace(
        settings, log_path=settings.log_path.with_name("eval.jsonl")
    )
    collection = open_collection(settings, pdf_sha256(settings.pdf_path), client, embedder)
    results, skipped = run_eval(
        questions, collection, eval_settings, load_cache(cache_path(settings)), reranker
    )
    return collection, {r.id: r for r in results}, summarize(results, skipped)


live_client = chromadb.PersistentClient(
    path=str(live.chroma_dir), settings=ChromaSettings(anonymized_telemetry=False)
)
_, base, base_sum = score(live, live_client)

with tempfile.TemporaryDirectory() as tmp:
    trial = dataclasses.replace(
        live, chroma_dir=Path(tmp) / "chroma", cache_dir=Path(tmp) / "cache"
    )
    client = chromadb.PersistentClient(
        path=str(trial.chroma_dir), settings=ChromaSettings(anonymized_telemetry=False)
    )
    print("building the throwaway index ...", flush=True)
    report = index_pdf(trial, client, embedder, rebuild=True)
    print("chunks written:", report.chunks_written, flush=True)
    collection, new, new_sum = score(trial, client)
    for page, needle in (
        (1030, "0.1 unit/kg/h"),
        (1029, "Nonketotic"),
        (2952, "Neonatal Hypocalcemia"),
    ):
        got = collection.get(include=["documents", "metadatas"])
        for d, m in zip(got["documents"], got["metadatas"], strict=True):
            if m["pdf_index"] + 1 == page and needle in d:
                print(f"p{page} label now: {m['context']}")
                break


def line(name, s):
    print(
        f"{name:<9} top-1 {s.top1_passed}/{s.top1_total}  false answers {s.false_answers}  "
        f"shown {s.shown_right}  hit@5 page {s.page_hit5} passage {s.passage_hit5}  "
        f"rule misses {s.rule_misses}  blind {s.blind_passed}/{s.blind_total}"
    )


line("baseline", base_sum)
line("alias fix", new_sum)
for qid in base:
    if base[qid].passed != new[qid].passed:
        print(
            f"  changed {qid}: baseline {'pass' if base[qid].passed else 'FAIL'} -> "
            f"{'pass' if new[qid].passed else 'FAIL'} ({new[qid].reason})"
        )
