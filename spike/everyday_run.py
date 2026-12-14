"""One run of the hold-out questions (tests/everyday.json) on the full index with today's settings.

Runs every question twice through the real ask(): without the model picker and with it. Nothing is
tuned on the result. Run: .venv/bin/python spike/holdout_run.py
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
from app.eval import ANSWER_CATEGORIES, for_scope, hit_is_right, judge, load_questions
from app.rerank import load_reranker
from app.search import hit_from_row, open_collection
from app.select import make_selector

s = load_settings()
c = open_collection(
    s,
    pdf_sha256(s.pdf_path),
    chromadb.PersistentClient(path=str(s.chroma_dir), settings=CS(anonymized_telemetry=False)),
    DefaultEmbeddingFunction(),
)
r, sel = load_reranker(s), make_selector(s)
qs = [for_scope(q, s.scope) for q in load_questions(Path("tests/everyday.json"))]
rows = {"no model": [], "with model": []}
for q in qs:
    for name, selector in (("no model", None), ("with model", sel)):
        resp = ask(q.question, c, s, None, r, selector)
        stored = (
            c.get(ids=[resp.trace.hits[0].id])["documents"][0]
            if resp.status == Status.ANSWER
            else None
        )
        res = judge(q, resp, stored)
        in5 = False
        if q.category in ANSWER_CATEGORIES:
            got = c.get(ids=[h.id for h in resp.trace.hits], include=["documents", "metadatas"])
            in5 = any(
                hit_is_right(q, hit_from_row(i, d, m, 0.0))
                for i, d, m in zip(got["ids"], got["documents"], got["metadatas"], strict=True)
            )
        rows[name].append((q, resp, res, in5))
for name, lst in rows.items():
    ans = [x for x in lst if x[0].category in ANSWER_CATEGORIES]
    un = [x for x in lst if x[0].category == "unanswerable"]
    print(
        f"\n== {name}: top-1 {sum(x[2].passed for x in ans)}/{len(ans)}; hit@5 {sum(x[3] for x in ans)}/{len(ans)}; false answers {sum(x[2].false_answer for x in un)}/{len(un)}"
    )
    for q, resp, res, in5 in lst:
        if not res.passed:
            print(f"   {q.id} {q.category}: {res.reason} | {resp.trace.selector}")
