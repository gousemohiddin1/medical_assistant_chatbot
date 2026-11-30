"""Why does the app refuse answerable questions? Tuning questions only (not the hold-out set).

For each answerable question that gets "I don't know", say which part refused: the re-ranker gate
(best score below the cutoff), the rare-word check, or the model saying "none".
Run: .venv/bin/python spike/refusal_diagnosis.py
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("CLINIC_SCOPE", "full")
import chromadb
from chromadb.config import Settings as CS
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

from app.ask import Status, ask
from app.config import load_settings, pdf_sha256
from app.eval import ANSWER_CATEGORIES, QUESTIONS_PATH, for_scope, load_questions
from app.rerank import load_reranker
from app.search import open_collection
from app.select import make_selector

s = load_settings()
c = open_collection(
    s,
    pdf_sha256(s.pdf_path),
    chromadb.PersistentClient(path=str(s.chroma_dir), settings=CS(anonymized_telemetry=False)),
    DefaultEmbeddingFunction(),
)
r, sel = load_reranker(s), make_selector(s)
for q in (for_scope(x, s.scope) for x in load_questions(QUESTIONS_PATH)):
    if q is None or q.category not in ANSWER_CATEGORIES:
        continue
    for name, selector in (("no model", None), ("model", sel)):
        resp = ask(q.question, c, s, None, r, selector)
        if resp.status != Status.NO_ANSWER:
            continue
        t = resp.trace
        scores = [round(h.score, 1) for h in t.hits if h.score is not None]
        pages = [h.pdf_page for h in t.hits]
        if t.missing_rare_words:
            cause = f"rare-word check ({t.missing_rare_words} word)"
        elif t.selector == "llm" and t.chosen_id == "none":
            cause = "model said none"
        elif scores and max(scores) < s.rerank_cutoff:
            cause = f"score gate (best {max(scores)} < {s.rerank_cutoff})"
        else:
            cause = f"other (selector {t.selector})"
        right = any(p in q.expected_pages for p in pages)
        print(
            f"{q.id:<12}{name:<9}{cause:<34} expected {q.expected_pages} candidates {pages} scores {scores} right page in candidates: {right}"
        )
