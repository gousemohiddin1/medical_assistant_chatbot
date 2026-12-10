"""Trial: the model picker (Haiku via OpenRouter) on top of hybrid search + re-ranker + rare-word check.

Runs the real ask() twice on every question of the scope: control (no model) and with the model
choosing among the re-ranked top 5. Sends the question and the 5 candidate chunks of each
non-rule question to OpenRouter. Run: CLINIC_SCOPE=full .venv/bin/python spike/selector_trial.py
"""

import dataclasses
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import chromadb
from chromadb.config import Settings as CS
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

from app.ask import Status, ask
from app.config import load_settings, pdf_sha256
from app.eval import (
    ANSWER_CATEGORIES,
    QUESTIONS_PATH,
    for_scope,
    judge,
    load_questions,
)
from app.rerank import load_reranker
from app.search import open_collection
from app.select import make_selector

s = load_settings()
if os.environ.get("RARE"):
    s = dataclasses.replace(s, rare_chunks=int(os.environ["RARE"]))
if os.environ.get("TOP_K"):
    s = dataclasses.replace(s, top_k=int(os.environ["TOP_K"]))
c = open_collection(
    s,
    pdf_sha256(s.pdf_path),
    chromadb.PersistentClient(path=str(s.chroma_dir), settings=CS(anonymized_telemetry=False)),
    DefaultEmbeddingFunction(),
)
r = load_reranker(s)
sel = make_selector(s)
qs = [for_scope(q, s.scope) for q in load_questions(QUESTIONS_PATH)]
qs = [q for q in qs if q]
rows = {"control": [], "model": []}
for q in qs:
    for name, selector in (("control", None), ("model", sel)):
        resp = ask(q.question, c, s, None, r, selector)
        stored = (
            c.get(ids=[resp.trace.hits[0].id])["documents"][0]
            if resp.status == Status.ANSWER
            else None
        )
        res = judge(q, resp, stored)
        rows[name].append((q, resp, res))
for name, lst in rows.items():
    ans = [x for x in lst if x[0].category in ANSWER_CATEGORIES]
    ok = [x for x in ans if x[2].passed]
    blind = [x for x in ans if x[0].blind and x[2].passed]
    false = [x[0].id for x in lst if x[2].false_answer]
    fails = sum(1 for x in lst if x[1].trace.selector == "llm_failed")
    print(
        f"{name}: top-1 {len(ok)}/{len(ans)}, blind {len(blind)}/5, false answers {false}, failed model calls {fails}"
    )
c_ok = {x[0].id for x in rows["control"] if x[0].category in ANSWER_CATEGORIES and x[2].passed}
m_ok = {x[0].id for x in rows["model"] if x[0].category in ANSWER_CATEGORIES and x[2].passed}
print("model fixed:", sorted(m_ok - c_ok))
print("model broke:", sorted(c_ok - m_ok))
tok = (
    sum((x[1].trace.tokens_sent or 0) for x in rows["model"]),
    sum((x[1].trace.tokens_received or 0) for x in rows["model"]),
)
print("tokens sent/received:", tok)
