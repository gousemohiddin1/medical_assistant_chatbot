"""Read-only: what each re-ranker gate value costs on the live indexes (labels on).

For every question the best passage after re-ranking is taken, as the app does. A gate value
then answers when that score is at or above it. Printed per value: right answers kept (strict
test: expected page and key phrase), right answers refused, unanswerable or off-book questions
wrongly answered (must be 0).

Run: .venv/bin/python spike/gate_sweep.py [slice|full]
"""

import dataclasses
import os
import sys
from pathlib import Path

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
from app.search import open_collection, search

settings = dataclasses.replace(load_settings(), scope=SCOPE)
client = chromadb.PersistentClient(
    path=str(settings.chroma_dir), settings=ChromaSettings(anonymized_telemetry=False)
)
collection = open_collection(
    settings, pdf_sha256(settings.pdf_path), client, DefaultEmbeddingFunction()
)
reranker = load_reranker(settings)


def best(question_text):
    ranked = rerank(reranker, question_text, search(collection, question_text, settings.top_k))
    return ranked[0]


scoped = [for_scope(q, SCOPE) for q in load_questions(QUESTIONS_PATH)]
scoped = [q for q in scoped if q is not None and check_question(q.question).kind == OK]
right, wrong_scores, other = [], [], {}
for q in scoped:
    if q.category in ANSWER_CATEGORIES:
        top = best(q.question)
        (right if hit_is_right(q, top) else wrong_scores).append((q.id, top.score))
    elif q.category == "unanswerable":
        other[q.id] = best(q.question).score
for ident, text in load_offbook(OFFBOOK_PATH):
    if check_question(text).kind == OK:
        other[ident] = best(text).score
print(f"scope {SCOPE}: {len(right)} right at top-1 (strict), {len(wrong_scores)} wrong at top-1")
print("right answers, lowest scores:", sorted((round(s, 2), i) for i, s in right)[:5])
print(
    "unanswerable/off-book, highest:",
    sorted(((round(s, 2), i) for i, s in other.items()), reverse=True)[:5],
)
print(f"{'gate':>6}{'right kept':>12}{'right refused':>15}{'false answers':>15}")
for gate in (0.0, 0.25, 0.5, 0.75, 0.9, 1.0, 1.15, 1.25, 1.5, 1.75):
    kept = sum(s >= gate for _, s in right)
    false = sum(s >= gate for s in other.values())
    print(f"{gate:>6.2f}{kept:>12}{len(right) - kept:>15}{false:>15}")
