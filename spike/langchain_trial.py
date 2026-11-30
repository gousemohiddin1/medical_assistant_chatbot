"""Read-only trial: the notebook's LangChain splitter on the slice, scored with this project's eval.

Each variant cuts every page on its own (so a chunk never crosses a page and keeps one page
number), embeds the chunks with the same MiniLM embedder in a throwaway Chroma folder, and runs
the questions through search (top 5) plus the current re-ranker. data/ is never touched.

Variants (the first is today's pipeline, as a control; it must reproduce 16/25):
  control      sentence packing, max 800 characters, on the cleaned page text
  lc-clean     RecursiveCharacterTextSplitter(1000, 200, notebook separators) on the cleaned text
  lc-clean-0   the same with no overlap (separates the overlap effect)
  lc-raw       the same config on the page's lines with newlines kept (closest to the notebook)
  lc-raw-safe  as lc-raw but with ". " instead of "." so numbers like 0.5 mg are not cut

Besides top-1 it prints how the chunks look: the share that start mid-sentence, the share that do
not end a sentence, and how many questions still have their key phrase whole inside one chunk on
an expected page (a phrase cut by a boundary can never pass the strict test).

Run: .venv/bin/python spike/langchain_trial.py
"""

import dataclasses
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["CLINIC_SCOPE"] = "slice"

import chromadb
from chromadb.config import Settings as ChromaSettings
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.config import load_settings, page_indexes
from app.eval import (
    ANSWER_CATEGORIES,
    OFFBOOK_PATH,
    QUESTIONS_PATH,
    for_scope,
    hit_is_right,
    load_offbook,
    load_questions,
    squash,
)
from app.extract import build_word_lists, clean_text, page_count, page_lines, read_pages
from app.index import chunk_page, lift_placeholders
from app.policy import OK, check_question
from app.rerank import load_reranker, rerank
from app.search import Hit

NOTEBOOK_SEPARATORS = ["\n\n", "\n", ".", " ", ""]
SAFE_SEPARATORS = ["\n\n", "\n", ". ", " ", ""]


def make_splitter(overlap, separators):
    return RecursiveCharacterTextSplitter(
        chunk_size=1000, chunk_overlap=overlap, separators=separators, add_start_index=False
    )


def variants(settings):
    """name -> function(page, word_lists) -> list of chunk texts."""

    def control(page, word_lists):
        text, _ = lift_placeholders(clean_text(page.raw_text, page.label, word_lists))
        return chunk_page(text, 800, settings.abbreviations)

    def on_clean(splitter):
        def run(page, word_lists):
            text, _ = lift_placeholders(clean_text(page.raw_text, page.label, word_lists))
            return splitter.split_text(text)

        return run

    def on_raw(splitter):
        def run(page, word_lists):
            return splitter.split_text("\n".join(page_lines(page.raw_text, page.label)))

        return run

    return {
        "control": control,
        "lc-clean": on_clean(make_splitter(200, NOTEBOOK_SEPARATORS)),
        "lc-clean-0": on_clean(make_splitter(0, NOTEBOOK_SEPARATORS)),
        "lc-raw": on_raw(make_splitter(200, NOTEBOOK_SEPARATORS)),
        "lc-raw-safe": on_raw(make_splitter(200, SAFE_SEPARATORS)),
    }


def build_collection(chunks_by_page, folder):
    client = chromadb.PersistentClient(
        path=str(folder), settings=ChromaSettings(anonymized_telemetry=False)
    )
    collection = client.get_or_create_collection(
        "trial",
        embedding_function=DefaultEmbeddingFunction(),
        configuration={"hnsw": {"space": "cosine"}},
    )
    ids, docs, metas = [], [], []
    for page, chunks in chunks_by_page.items():
        for number, text in enumerate(chunks):
            if text.strip():
                ids.append(f"{page}:{number}")
                docs.append(text)
                metas.append({"pdf_index": page})
    for start in range(0, len(ids), 500):
        s = slice(start, start + 500)
        collection.upsert(ids=ids[s], documents=docs[s], metadatas=metas[s])
    return collection, len(ids)


def retrieve(collection, question, k=5):
    result = collection.query(
        query_texts=[question], n_results=k, include=["documents", "metadatas", "distances"]
    )
    rows = zip(
        result["ids"][0],
        result["documents"][0],
        result["metadatas"][0],
        result["distances"][0],
        strict=True,
    )
    return [Hit(i, d, "", m["pdf_index"], "", False, False, dist) for i, d, m, dist in rows]


def shape(chunks_by_page, answerable):
    """How the chunks look, and whether each key phrase survives whole inside one chunk."""
    texts = [t.strip() for chunks in chunks_by_page.values() for t in chunks if t.strip()]
    mid_start = sum(not t[0].isupper() and not t[0].isdigit() and t[0] != "•" for t in texts)
    open_end = sum(t[-1] not in ".?!)" for t in texts)
    intact = 0
    for q in answerable:
        phrase = squash(q.must_contain) if q.must_contain else ""
        if not phrase:
            intact += 1
            continue
        pages = [p - 1 for p in q.expected_pages]
        if any(phrase in squash(t) for p in pages for t in chunks_by_page.get(p, [])):
            intact += 1
    return {
        "mid_start": 100 * mid_start / len(texts),
        "open_end": 100 * open_end / len(texts),
        "median_len": statistics.median(len(t) for t in texts),
        "intact": intact,
    }


def evaluate(collection, reranker, answerable, others):
    strict = page_only = blind = 0
    wrong, right_scores, ms = [], [], []
    for q in answerable:
        started = time.perf_counter()
        ranked = rerank(reranker, q.question, retrieve(collection, q.question))
        ms.append((time.perf_counter() - started) * 1000)
        top = ranked[0] if ranked else None
        ok = top is not None and hit_is_right(q, top)
        strict += ok
        blind += ok and q.blind
        page_only += top is not None and top.pdf_index + 1 in q.expected_pages
        if ok:
            right_scores.append(top.score)
        else:
            wrong.append(q.id)
    other_scores = {}
    for ident, text in others:
        ranked = rerank(reranker, text, retrieve(collection, text))
        other_scores[ident] = ranked[0].score if ranked else float("-inf")
    return {
        "strict": strict,
        "page_only": page_only,
        "blind": blind,
        "wrong": wrong,
        "false": [i for i, s in other_scores.items() if s >= 1.75],
        "top_other": max(other_scores.values()),
        "min_right": min(right_scores) if right_scores else float("nan"),
        "ms": statistics.median(ms),
    }


def main():
    base = dataclasses.replace(load_settings(), scope="slice")
    reranker = load_reranker(base)
    if reranker is None:
        print("Need the re-ranker model.")
        return 2
    scoped = [for_scope(q, "slice") for q in load_questions(QUESTIONS_PATH)]
    scoped = [q for q in scoped if q is not None and check_question(q.question).kind == OK]
    answerable = [q for q in scoped if q.category in ANSWER_CATEGORIES]
    others = [(q.id, q.question) for q in scoped if q.category == "unanswerable"]
    others += [(i, t) for i, t in load_offbook(OFFBOOK_PATH) if check_question(t).kind == OK]
    pdf = base.pdf_path
    pages = [p for p in read_pages(pdf, page_indexes(base, page_count(pdf))) if not p.failed]
    word_lists = build_word_lists(pages)
    n = len(answerable)
    print(f"slice: {n} answerable, {len(others)} unanswerable/off-book; top 5 re-ranked")
    print(
        f"{'variant':<13}{'chunks':>7}{'strict':>8}{'page only':>11}{'blind':>7}{'false@1.75':>12}"
        f"{'top unans.':>12}{'min right':>11}{'ms':>5}"
    )
    shapes, details = {}, []
    with tempfile.TemporaryDirectory() as tmp:
        for name, cut in variants(base).items():
            chunks_by_page = {p.pdf_index: cut(p, word_lists) for p in pages}
            collection, count = build_collection(chunks_by_page, Path(tmp) / name)
            r = evaluate(collection, reranker, answerable, others)
            shapes[name] = shape(chunks_by_page, answerable)
            details.append((name, r))
            print(
                f"{name:<13}{count:>7}{r['strict']:>5}/{n:<2}{r['page_only']:>8}/{n:<2}"
                f"{r['blind']:>4}/5{len(r['false']):>12}{r['top_other']:>12.2f}"
                f"{r['min_right']:>11.2f}{r['ms']:>5.0f}"
            )
    print(
        f"\n{'variant':<13}{'median chars':>13}{'start mid-sentence':>20}{'no sentence end':>17}"
        f"{'phrase intact':>15}"
    )
    for name, s in shapes.items():
        print(
            f"{name:<13}{s['median_len']:>13.0f}{s['mid_start']:>19.1f}%{s['open_end']:>16.1f}%"
            f"{s['intact']:>12}/{n}"
        )
    for name, r in details:
        print(f"{name}: wrong {r['wrong']}; false {r['false']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
