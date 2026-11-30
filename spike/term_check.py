"""Read-only trial: refuse when a rare word of the question is missing from the best passage.

For each question: take the best re-ranked passage, find the question words that are rare in the
book (document frequency <= RARE chunks), and report those that the passage lacks. Words match by
their first 5 letters, so plurals and endings do not matter.
Run: .venv/bin/python spike/term_check.py [slice|full]
"""

import dataclasses
import os
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
SCOPE = sys.argv[1] if len(sys.argv) > 1 else "full"
os.environ["CLINIC_SCOPE"] = SCOPE
import chromadb
from chromadb.config import Settings as CS
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

from app.config import load_settings, pdf_sha256
from app.eval import (
    ANSWER_CATEGORIES,
    OFFBOOK_PATH,
    QUESTIONS_PATH,
    for_scope,
    load_offbook,
    load_questions,
)
from app.policy import OK, check_question
from app.rerank import load_reranker, rerank
from app.search import open_collection, search

WORD = re.compile(r"[a-z]{5,}")
STEM = 5
s = dataclasses.replace(load_settings(), scope=SCOPE)
c = open_collection(
    s,
    pdf_sha256(s.pdf_path),
    chromadb.PersistentClient(path=str(s.chroma_dir), settings=CS(anonymized_telemetry=False)),
    DefaultEmbeddingFunction(),
)
r = load_reranker(s)
docs = c.get(include=["documents"])["documents"]
df = Counter()
for d in docs:
    df.update({w[:STEM] for w in WORD.findall(d.lower())})
qs = [for_scope(q, SCOPE) for q in load_questions(QUESTIONS_PATH)]
qs = [q for q in qs if q and check_question(q.question).kind == OK]
ans = [(q.id, q.question, True) for q in qs if q.category in ANSWER_CATEGORIES]
oth = [(q.id, q.question, False) for q in qs if q.category == "unanswerable"]
oth += [(i, t, False) for i, t in load_offbook(OFFBOOK_PATH) if check_question(t).kind == OK]
rows = []
for ident, text, is_ans in ans + oth:
    hits = rerank(r, text, search(c, text, 5))
    top = hits[0]
    passage = top.search_text.lower()
    have = {w[:STEM] for w in WORD.findall(passage)}
    words = {w[:STEM]: w for w in WORD.findall(text.lower())}
    rows.append((ident, is_ans, top.score, [(w, df[k]) for k, w in words.items() if k not in have]))

for limit in (100, 300, 1000, 3000):
    for need in (1, 2):
        bad = [
            i for i, a, sc, m in rows if a and sc >= 1.75 and sum(n <= limit for _, n in m) >= need
        ]
        got = [
            i
            for i, a, sc, m in rows
            if not a and sc >= 1.75 and sum(n <= limit for _, n in m) >= need
        ]
        print(
            f"df<={limit} missing>={need}: answers refused {len(bad)} {bad}; unanswerable caught {got}"
        )
print()
for i, a, sc, m in rows:
    if a and sc >= 1.75 and len(m) >= 2:
        print(i, round(sc, 2), m)
