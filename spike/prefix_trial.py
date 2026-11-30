"""Read-only trial: put "chapter > disease > section" in front of each chunk, for search only.

Many answer chunks never name the disease they are about ("Treatment is IV immune globulin ..."):
the name sits in a heading on the line above, and cleanup joins it into the running text. This
adds the context back in front of the text that is embedded (and, in one variant, re-ranked). The
quote shown to the user would stay the stored chunk text; only the search sees the prefix.

Context per chunk:
  chapter  the "Chapter N. Title" line of the page footer
  disease  the last heading that is not a section name (carried over from earlier pages)
  section  the last heading from SECTION_NAMES since that disease started

Variants (slice, pool 5, current embedder and re-ranker; throwaway index in a temp folder):
  control        no prefix (today's chunks; must reproduce 16/25)
  embed-only     prefix is embedded; the re-ranker reads the original text
  embed+rerank   prefix is embedded and re-ranked
  disease-only   as embed+rerank but only "disease > section" (no chapter)

Run: .venv/bin/python spike/prefix_trial.py [--full]   (the full book takes about 10 minutes)
"""

import dataclasses
import os
import re
import statistics
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))
SCOPE = "full" if "--full" in sys.argv else "slice"
os.environ["CLINIC_SCOPE"] = SCOPE

import chromadb
from chromadb.config import Settings as ChromaSettings
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
from heading_check import FOOTER_START, find_headings, page_lines

from app.config import load_settings, page_indexes
from app.eval import (
    ANSWER_CATEGORIES,
    OFFBOOK_PATH,
    QUESTIONS_PATH,
    for_scope,
    hit_is_right,
    load_offbook,
    load_questions,
)
from app.extract import build_word_lists, clean_text, page_count, read_pages
from app.index import chunk_page, lift_placeholders
from app.policy import OK, check_question
from app.rerank import load_reranker, rerank
from app.search import Hit

SECTION_NAMES = {
    "Symptoms and Signs",
    "Etiology",
    "Prognosis",
    "Treatment",
    "Pathophysiology",
    "Diagnosis",
    "Classification",
    "Evaluation",
    "Epidemiology",
    "Procedure",
    "Overview",
    "Key Points",
    "Prevention",
    "Complications",
    "Screening",
    "Definition",
    "Indications",
    "Contraindications",
    "Technique",
}


def chapter_of(raw_text):
    lines = raw_text.split("\n")
    for number, line in enumerate(lines):
        if line.startswith(FOOTER_START) and number + 1 < len(lines):
            following = lines[number + 1].strip()
            if following.startswith("Chapter"):
                return following
    return ""


def heading_positions(text, headings):
    """(offset in the cleaned text, heading) for each heading, found in order."""
    found, start = [], 0
    for _, heading in headings:
        pattern = r"(?:(?<=[.?!] )|^)" + r"\s+".join(re.escape(w) for w in heading.split())
        match = re.compile(pattern + r"(?= [A-Z])").search(text, start)
        if match:
            found.append((match.start(), heading))
            start = match.end()
    return found


def chunk_texts_with_context(pages, settings, word_lists):
    """Per page: [(chunk text, chapter, disease, section)], with state carried across pages."""
    disease, section = "", ""
    result = {}
    for page in sorted(pages, key=lambda p: p.pdf_index):
        text, _ = lift_placeholders(clean_text(page.raw_text, page.label, word_lists))
        headings = find_headings(page_lines(page.raw_text))
        marks = heading_positions(text, headings)
        chapter = chapter_of(page.raw_text)
        chunks, offset, rows = chunk_page(text, 800, settings.abbreviations), 0, []
        for chunk in chunks:
            where = text.find(chunk[:60], offset)
            where = offset if where < 0 else where
            offset = where
            while marks and marks[0][0] <= where:
                _, name = marks.pop(0)
                if name in SECTION_NAMES:
                    section = name
                else:
                    disease, section = name, ""
            rows.append((chunk, chapter, disease, section))
        for _, name in marks:  # headings after the last chunk start still change the state
            if name in SECTION_NAMES:
                section = name
            else:
                disease, section = name, ""
        result[page.pdf_index] = rows
    return result


def prefix_for(variant, chapter, disease, section):
    parts = [chapter, disease, section] if variant != "disease-only" else [disease, section]
    parts = [p for p in parts if p]
    return " > ".join(parts) + ": " if parts else ""


def build(rows_by_page, variant, folder):
    client = chromadb.PersistentClient(
        path=str(folder), settings=ChromaSettings(anonymized_telemetry=False)
    )
    collection = client.get_or_create_collection(
        "trial",
        embedding_function=DefaultEmbeddingFunction(),
        configuration={"hnsw": {"space": "cosine"}},
    )
    ids, docs, metas = [], [], []
    for page, rows in rows_by_page.items():
        for number, (text, chapter, disease, section) in enumerate(rows):
            prefix = "" if variant == "control" else prefix_for(variant, chapter, disease, section)
            ids.append(f"{page}:{number}")
            docs.append(prefix + text)
            metas.append({"pdf_index": page, "orig": text, "prefixed": prefix + text})
    for start in range(0, len(ids), 500):
        s = slice(start, start + 500)
        collection.upsert(ids=ids[s], documents=docs[s], metadatas=metas[s])
    return collection


def retrieve(collection, question, variant, k=5):
    result = collection.query(
        query_texts=[question], n_results=k, include=["metadatas", "distances"]
    )
    hits = []
    for chunk_id, meta, dist in zip(
        result["ids"][0], result["metadatas"][0], result["distances"][0], strict=True
    ):
        # embed-only: the re-ranker and the judge read the original text, as the app would quote
        text = meta["prefixed"] if variant in ("embed+rerank", "disease-only") else meta["orig"]
        hits.append(Hit(chunk_id, text, "", meta["pdf_index"], "", False, False, dist))
    return hits


def evaluate(collection, variant, reranker, answerable, others):
    strict = page_only = blind = 0
    wrong, right_scores, ms = [], [], []
    for q in answerable:
        started = time.perf_counter()
        ranked = rerank(reranker, q.question, retrieve(collection, q.question, variant))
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
    other = {}
    for ident, text in others:
        ranked = rerank(reranker, text, retrieve(collection, text, variant))
        other[ident] = ranked[0].score if ranked else float("-inf")
    return {
        "strict": strict,
        "page_only": page_only,
        "blind": blind,
        "wrong": wrong,
        "false": [i for i, s in other.items() if s >= 1.75],
        "top_other": max(other.values()),
        "min_right": min(right_scores) if right_scores else float("nan"),
        "ms": statistics.median(ms),
    }


def main():
    base = dataclasses.replace(load_settings(), scope=SCOPE)
    reranker = load_reranker(base)
    if reranker is None:
        print("Need the re-ranker model.")
        return 2
    scoped = [for_scope(q, SCOPE) for q in load_questions(QUESTIONS_PATH)]
    scoped = [q for q in scoped if q is not None and check_question(q.question).kind == OK]
    answerable = [q for q in scoped if q.category in ANSWER_CATEGORIES]
    others = [(q.id, q.question) for q in scoped if q.category == "unanswerable"]
    others += [(i, t) for i, t in load_offbook(OFFBOOK_PATH) if check_question(t).kind == OK]
    pdf = base.pdf_path
    pages = [p for p in read_pages(pdf, page_indexes(base, page_count(pdf))) if not p.failed]
    word_lists = build_word_lists(pages)
    rows_by_page = chunk_texts_with_context(pages, base, word_lists)
    flat = [r for rows in rows_by_page.values() for r in rows]
    with_disease = sum(bool(r[2]) for r in flat)
    with_section = sum(bool(r[3]) for r in flat)
    print(
        f"chunks {len(flat)}; with a disease name {with_disease}; with a section {with_section}; "
        f"with a chapter {sum(bool(r[1]) for r in flat)}"
    )
    n = len(answerable)
    print(f"{SCOPE}: {n} answerable, {len(others)} unanswerable/off-book; pool 5")
    print(
        f"{'variant':<14}{'strict':>8}{'page only':>11}{'blind':>7}{'false@1.75':>12}"
        f"{'top unans.':>12}{'min right':>11}{'ms':>5}"
    )
    details = []
    with tempfile.TemporaryDirectory() as tmp:
        for variant in ("control", "embed-only", "embed+rerank", "disease-only"):
            collection = build(rows_by_page, variant, Path(tmp) / variant)
            r = evaluate(collection, variant, reranker, answerable, others)
            details.append((variant, r))
            print(
                f"{variant:<14}{r['strict']:>5}/{n:<2}{r['page_only']:>8}/{n:<2}{r['blind']:>4}/5"
                f"{len(r['false']):>12}{r['top_other']:>12.2f}{r['min_right']:>11.2f}{r['ms']:>5.0f}"
            )
    for variant, r in details:
        print(f"{variant}: wrong {r['wrong']}; false {r['false']}")
    example = next((r for r in flat if r[2] and r[3]), None)
    if example:
        print("\nexample prefix:", prefix_for("embed+rerank", *example[1:]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
