"""Phase 1, step 9: time, chunk count and size estimates.

Throwaway measurement script. Run from the repository root:
    .venv/bin/python spike/timing.py

Embeds the chunks of the sample pages with Chroma's default embedder (local), writes them
to a real Chroma folder, measures its size, and extrapolates to the whole book.
"""

import collections
import shutil
import time

import chromadb
from chromadb.config import Settings
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
from chunker import chunk_page
from cleanup import build_word_lists, join_lines, page_lines
from common import CACHE_DIR, PAGES_CACHE, load_pages, sample_indexes

BODY_LIMIT = 3600
TEST_DIR = CACHE_DIR / "chroma_timing"
BATCH = 500


def folder_size(path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def main() -> int:
    pages = load_pages()
    start = time.perf_counter()
    all_lines = [page_lines(p) for p in pages]
    words, compounds = build_word_lists(all_lines)
    cleaned = [
        join_lines(lines, words, compounds, collections.Counter())
        for lines in all_lines
    ]
    t_clean = time.perf_counter() - start
    body = [
        i
        for i, p in enumerate(pages)
        if p["label"].isdigit() and int(p["label"]) < BODY_LIMIT and cleaned[i]
    ]
    start = time.perf_counter()
    chunks_by_page = {i: chunk_page(cleaned[i], 800) for i in body}
    t_chunk = time.perf_counter() - start
    n_chunks = sum(len(c) for c in chunks_by_page.values())
    n_chars = sum(len(c["text"]) for cs in chunks_by_page.values() for c in cs)
    print(f"body pages {len(body)}; chunks {n_chunks}; characters {n_chars}")
    print(
        f"per page: {n_chars / len(body):.0f} characters, {n_chunks / len(body):.2f} chunks; "
        f"per chunk {n_chars / n_chunks:.0f} characters"
    )
    print(f"cleanup of the whole book {t_clean:.1f} s; chunking {t_chunk:.1f} s")

    sample = [i for i in sample_indexes(len(pages)) if i in chunks_by_page]
    texts = [c["text"] for i in sample for c in chunks_by_page[i]]
    ids = [f"{i}:{n}" for i in sample for n in range(len(chunks_by_page[i]))]
    sample_chars = sum(len(t) for t in texts)
    print(
        f"\nsample: {len(sample)} pages, {len(texts)} chunks, {sample_chars} characters"
    )

    embedder = DefaultEmbeddingFunction()
    start = time.perf_counter()
    embedder(["warm up"])
    t_load = time.perf_counter() - start
    start = time.perf_counter()
    for k in range(0, len(texts), BATCH):
        embedder(texts[k : k + BATCH])
    t_embed = time.perf_counter() - start
    per_chunk = t_embed / len(texts)
    print(
        f"first call (model load) {t_load:.2f} s; embedding {t_embed:.1f} s = {per_chunk * 1000:.1f} ms per chunk"
    )

    shutil.rmtree(TEST_DIR, ignore_errors=True)
    client = chromadb.PersistentClient(
        path=str(TEST_DIR), settings=Settings(anonymized_telemetry=False)
    )
    coll = client.create_collection(
        "timing",
        embedding_function=embedder,
        configuration={"hnsw": {"space": "cosine"}},
    )
    start = time.perf_counter()
    for k in range(0, len(texts), BATCH):
        coll.upsert(ids=ids[k : k + BATCH], documents=texts[k : k + BATCH])
    t_upsert = time.perf_counter() - start
    size = folder_size(TEST_DIR)
    print(
        f"upsert with embedding {t_upsert:.1f} s; Chroma folder {size / 1e6:.2f} MB = "
        f"{size / len(texts) / 1000:.1f} kB per chunk ({size / sample_chars:.1f} bytes per character)"
    )

    print(
        "\n=== extrapolation to the whole book (body pages, index and contents left out)"
    )
    embed_total = per_chunk * n_chunks
    size_total = size / len(texts) * n_chunks
    print(
        f"chunks: {n_chunks} (sample gives {len(texts) / len(sample) * len(body):.0f} from chunks per page)"
    )
    print(
        f"embedding: {n_chunks} x {per_chunk * 1000:.1f} ms = {embed_total / 60:.1f} min"
    )
    print(
        f"extraction (step 3): 165 s = 2.8 min; cleanup {t_clean:.0f} s; chunking {t_chunk:.0f} s"
    )
    print(
        f"whole index time: about {(embed_total + 165 + t_clean + t_chunk) / 60:.1f} min"
    )
    print(
        f"Chroma folder: {size / len(texts) / 1000:.1f} kB x {n_chunks} = {size_total / 1e6:.0f} MB"
    )
    print(
        f"raw-page cache (pages_raw.jsonl): {PAGES_CACHE.stat().st_size / 1e6:.1f} MB; "
        f"embedder cache: {folder_size(PAGES_CACHE.parent.parent.parent.parent / 'x') if False else 'see step 6'}"
    )
    shutil.rmtree(TEST_DIR, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
