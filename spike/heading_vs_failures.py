"""Read-only: are the chunks ranked first for failed questions more often heading-straddlers?

Cross-tabulates (top-1 chunk straddles a heading) x (top-1 is right) on the slice questions,
using heading_check's own detector and the live slice index.
Run: .venv/bin/python spike/heading_vs_failures.py
"""

import dataclasses
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ["CLINIC_SCOPE"] = "slice"

import chromadb
from chromadb.config import Settings as ChromaSettings
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
from heading_check import find_headings, page_lines, straddle

from app.config import load_settings, page_indexes, pdf_sha256
from app.eval import (
    ANSWER_CATEGORIES,
    QUESTIONS_PATH,
    for_scope,
    hit_is_right,
    load_questions,
)
from app.extract import build_word_lists, page_count, read_pages
from app.index import build_chunks
from app.policy import OK, check_question
from app.rerank import load_reranker, rerank
from app.search import open_collection, search

settings = dataclasses.replace(load_settings(), scope="slice")
pdf = settings.pdf_path
pages = [p for p in read_pages(pdf, page_indexes(settings, page_count(pdf))) if not p.failed]
word_lists = build_word_lists(pages)
flag = {}
for page in pages:
    headings = [h for _, h in find_headings(page_lines(page.raw_text))]
    for chunk in build_chunks(page, pdf_sha256(pdf), settings, word_lists):
        flag[chunk.id] = any(straddle(chunk.text, h) for h in headings)
client = chromadb.PersistentClient(
    path=str(settings.chroma_dir), settings=ChromaSettings(anonymized_telemetry=False)
)
collection = open_collection(settings, pdf_sha256(pdf), client, DefaultEmbeddingFunction())
reranker = load_reranker(settings)
table = {(s, r): [] for s in (True, False) for r in (True, False)}
for original in load_questions(QUESTIONS_PATH):
    q = for_scope(original, "slice")
    if q is None or q.category not in ANSWER_CATEGORIES or check_question(q.question).kind != OK:
        continue
    top = rerank(reranker, q.question, search(collection, q.question, 5))[0]
    table[(flag[top.id], hit_is_right(q, top))].append(q.id)
print("top-1 chunk straddles a heading?  right / wrong")
for s in (True, False):
    print(
        f"  {'yes' if s else 'no ':<4} {len(table[(s, True)]):>3} right, {len(table[(s, False)]):>3} wrong"
    )
print("wrong with a straddling top-1:", table[(True, False)])
print("share of all chunks that straddle:", f"{100 * sum(flag.values()) / len(flag):.1f}%")
