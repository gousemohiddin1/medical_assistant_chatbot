"""Read-only miss analysis for the chunking trial (parent-child, step 1).

For every answerable question it asks: where is the right chunk, and when it is missing from the
top 5, is the key fact in a neighbouring chunk of something the search did return?

Nothing is written to the index. Run (from the repo root):
    .venv/bin/python spike/miss_analysis.py --scope slice
    .venv/bin/python spike/miss_analysis.py --scope full

"Right chunk" is the evaluation's own test (`hit_is_right`): the PDF page is expected and the key
phrase is in the chunk text. A full-scope question promoted from the slice has no key phrase, so
it is judged by page only; the "fact in a neighbour" analysis needs a phrase and skips those.
"""

import argparse
import dataclasses
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import chromadb
from chromadb.config import Settings as ChromaSettings
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

from app.config import load_settings, pdf_sha256
from app.eval import (
    ANSWER_CATEGORIES,
    QUESTIONS_PATH,
    for_scope,
    hit_is_right,
    load_questions,
    squash,
)
from app.policy import OK, check_question
from app.rerank import load_reranker, rerank
from app.search import open_collection, search

POOL = 30  # how deep the cosine search looks for the right chunk


def page_chunks(collection: chromadb.Collection, pdf_index: int) -> list[tuple[int, str]]:
    """(chunk_no, text) of every chunk on one page, in reading order."""
    got = collection.get(where={"pdf_index": pdf_index}, include=["documents", "metadatas"])
    rows = [(m["chunk_no"], d) for d, m in zip(got["documents"], got["metadatas"], strict=True)]
    return sorted(rows)


def analyse(settings, collection, reranker, questions):
    rows = []
    for original in questions:
        q = for_scope(original, settings.scope)
        if q is None or q.category not in ANSWER_CATEGORIES:
            continue
        if check_question(q.question).kind != OK:
            continue
        pool = search(collection, q.question, POOL)
        right_rank = next((i + 1 for i, h in enumerate(pool) if hit_is_right(q, h)), None)
        top5 = pool[:5]
        ranked = rerank(reranker, q.question, top5) if reranker and top5 else top5
        first_right = next((i + 1 for i, h in enumerate(ranked) if hit_is_right(q, h)), None)
        row = {
            "id": q.id,
            "phrase": bool(q.must_contain),
            "cosine_rank": right_rank,  # None: not in the top POOL
            "rerank_pos": first_right,  # None: not in the top 5
            "top1_ok": first_right == 1,
        }
        if (
            q.must_contain
            and right_rank is None
            or (q.must_contain and right_rank and right_rank > 5)
        ):
            row.update(neighbour_analysis(collection, q, pool))
        rows.append(row)
    return rows


def neighbour_analysis(collection, q, pool):
    """For a miss: is the key fact in a chunk next to one the search returned?"""
    phrase = squash(q.must_contain)
    # Where is the fact in the book? Look at every chunk of the expected pages.
    fact_chunks = []  # (pdf_index, chunk_no, n_chunks_on_page, chars)
    split_across = False
    for page in q.expected_pages:
        chunks = page_chunks(collection, page - 1)
        for no, text in chunks:
            if phrase in squash(text):
                fact_chunks.append((page - 1, no, len(chunks), len(text)))
        joined = squash("".join(t for _, t in chunks))
        if phrase in joined and not any(phrase in squash(t) for _, t in chunks):
            split_across = True  # the phrase itself is cut by a chunk boundary
    out = {
        "fact_in_one_chunk": bool(fact_chunks),
        "phrase_split_across_chunks": split_across,
        "fact_position": [(f[1], f[2]) for f in fact_chunks][:3],
    }
    # Distance, in chunks on the same page, from any returned chunk to a chunk holding the fact.
    best = None
    for rank, hit in enumerate(pool, start=1):
        for page, no, _, _ in fact_chunks:
            if hit.pdf_index == page:
                gap = abs(int(hit.id.rsplit(":", 1)[1]) - no)
                if best is None or (gap, rank) < (best[0], best[1]):
                    best = (gap, rank)
    out["nearest_retrieved_same_page"] = best  # (chunks away, its cosine rank)
    out["page_retrieved_in_top5"] = any(h.pdf_index + 1 in q.expected_pages for h in pool[:5])
    out["page_retrieved_in_pool"] = any(h.pdf_index + 1 in q.expected_pages for h in pool)
    return out


def report(rows):
    n = len(rows)
    print(f"answerable questions analysed: {n}")
    top1 = sum(r["top1_ok"] for r in rows)
    in5 = sum(r["rerank_pos"] is not None for r in rows)
    in10 = sum(r["cosine_rank"] is not None and r["cosine_rank"] <= 10 for r in rows)
    inpool = sum(r["cosine_rank"] is not None for r in rows)
    print(f"  re-ranked top-1 right: {top1}")
    print(f"  right chunk in cosine top 5: {in5}, top 10: {in10}, top {POOL}: {inpool}")
    print()
    print(f"{'id':<16}{'cos rank':>9}{'rerank pos':>11}  notes")
    for r in rows:
        if r["top1_ok"]:
            continue
        notes = []
        if "fact_in_one_chunk" in r:
            if not r["fact_in_one_chunk"]:
                notes.append(
                    "phrase in no single chunk"
                    + (" (split by a boundary)" if r["phrase_split_across_chunks"] else "")
                )
            else:
                notes.append(f"fact at chunk {r['fact_position']} (no, of n)")
            near = r["nearest_retrieved_same_page"]
            notes.append(
                f"nearest returned chunk on that page: {near[0]} away (cos rank {near[1]})"
                if near
                else "no returned chunk on that page"
            )
            notes.append("page in top5" if r["page_retrieved_in_top5"] else "page not in top5")
        elif not r["phrase"]:
            notes.append("page-only question")
        print(
            f"{r['id']:<16}{r['cosine_rank'] or '-'!s:>9}{r['rerank_pos'] or '-'!s:>11}  {'; '.join(notes)}"
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scope", choices=("slice", "full"), default="slice")
    args = parser.parse_args()
    os.environ["CLINIC_SCOPE"] = args.scope
    settings = load_settings()
    client = chromadb.PersistentClient(
        path=str(settings.chroma_dir), settings=ChromaSettings(anonymized_telemetry=False)
    )
    collection = open_collection(
        settings, pdf_sha256(settings.pdf_path), client, DefaultEmbeddingFunction()
    )
    if collection is None:
        print(f"No {args.scope} index found. Run: CLINIC_SCOPE={args.scope} python -m app.index")
        return 2
    reranker = load_reranker(settings)
    questions = load_questions(QUESTIONS_PATH)
    print(
        f"scope: {args.scope}; chunks in index: {collection.count()}; re-ranker: {bool(reranker)}"
    )
    scoped = dataclasses.replace(settings, scope=args.scope)
    report(analyse(scoped, collection, reranker, questions))
    wrong_first_detail(scoped, collection, reranker, questions)
    return 0


def wrong_first_detail(settings, collection, reranker, questions):
    """For questions whose right chunk is in the top 5 but not first: what came first instead?

    Same page and a chunk away would mean a parent (the chunk plus neighbours) could help.
    A different page means the re-ranker simply preferred another passage.
    """
    print("\nright chunk in the top 5 but not first: what was ranked first?")
    for original in questions:
        q = for_scope(original, settings.scope)
        if q is None or q.category not in ANSWER_CATEGORIES:
            continue
        if check_question(q.question).kind != OK:
            continue
        top5 = search(collection, q.question, 5)
        ranked = rerank(reranker, q.question, top5) if reranker and top5 else top5
        if not ranked or hit_is_right(q, ranked[0]):
            continue
        if not any(hit_is_right(q, h) for h in ranked):
            continue
        right = next(h for h in ranked if hit_is_right(q, h))
        first = ranked[0]
        same_page = first.pdf_index == right.pdf_index
        gap = abs(int(first.id.rsplit(":", 1)[1]) - int(right.id.rsplit(":", 1)[1]))
        where = f"same page, {gap} chunk(s) away" if same_page else "a different page"
        print(
            f"  {q.id:<12} first: {where}; right chunk was position "
            f"{ranked.index(right) + 1} (score {first.score:.2f} vs {right.score:.2f})"
        )


if __name__ == "__main__":
    raise SystemExit(main())
