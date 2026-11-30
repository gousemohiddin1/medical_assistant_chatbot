"""Read-only: for questions whose right chunk is in the top 5 but not ranked first, print the
question, the chunk ranked first and the right chunk side by side.

Run: .venv/bin/python spike/by_eye.py plain-03 plain-04 ...   (scope: full)
"""

import os
import sys
import textwrap
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["CLINIC_SCOPE"] = "full"

import chromadb
from chromadb.config import Settings as ChromaSettings
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

from app.config import load_settings, pdf_sha256
from app.eval import QUESTIONS_PATH, for_scope, hit_is_right, load_questions
from app.rerank import load_reranker, rerank
from app.search import open_collection, search


def show(label, hit):
    page = hit.pdf_index + 1
    no = hit.id.rsplit(":", 1)[1]
    print(
        f"  [{label}] PDF p.{page}, chunk {no}, score {hit.score:.2f}, distance {hit.distance:.2f}"
    )
    print(textwrap.fill(hit.text, 100, initial_indent="    ", subsequent_indent="    "))


def main(ids):
    settings = load_settings()
    client = chromadb.PersistentClient(
        path=str(settings.chroma_dir), settings=ChromaSettings(anonymized_telemetry=False)
    )
    collection = open_collection(
        settings, pdf_sha256(settings.pdf_path), client, DefaultEmbeddingFunction()
    )
    reranker = load_reranker(settings)
    by_id = {q.id: q for q in load_questions(QUESTIONS_PATH)}
    for ident in ids:
        q = for_scope(by_id[ident], "full")
        ranked = rerank(reranker, q.question, search(collection, q.question, 5))
        right = next((h for h in ranked if hit_is_right(q, h)), None)
        print(f"\n=== {ident}: {q.question}")
        print(f"  expected PDF pages {q.expected_pages}; key phrase: {q.must_contain!r}")
        show("ranked first", ranked[0])
        if right is not None and right is not ranked[0]:
            show(f"right chunk, position {ranked.index(right) + 1}", right)


if __name__ == "__main__":
    main(sys.argv[1:])
