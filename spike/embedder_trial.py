"""Read-only trial: bge-small-en-v1.5 as the embedder instead of all-MiniLM-L6-v2.

Same chunks and labels (built with the app's own `build_chunks`), same re-ranker, same questions
and same judge. Only the model that embeds the chunks and the question changes. Each variant gets
a throwaway Chroma folder in a temp directory; data/ is never touched.

Variants:
  minilm        today's embedder (control; must reproduce the real eval: 18/25 slice, 21/31 full)
  bge           bge-small, the question embedded as it is
  bge+instr     bge-small, the question prefixed with BGE's search instruction

bge-small takes 512 tokens (MiniLM 256) and pools the first token ([CLS]) and normalises.

Run: .venv/bin/python spike/embedder_trial.py [--full]   (the full book takes about 15 minutes)
"""

import dataclasses
import os
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
SCOPE = "full" if "--full" in sys.argv else "slice"
os.environ["CLINIC_SCOPE"] = SCOPE

import chromadb
import onnxruntime
from chromadb.config import Settings as ChromaSettings
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
from tokenizers import Tokenizer

from app.config import load_settings, page_indexes, pdf_sha256
from app.context import ContextState
from app.eval import (
    ANSWER_CATEGORIES,
    OFFBOOK_PATH,
    QUESTIONS_PATH,
    for_scope,
    hit_is_right,
    load_offbook,
    load_questions,
)
from app.extract import build_word_lists, page_count, read_pages
from app.index import build_chunks, chunk_metadata
from app.policy import OK, check_question
from app.rerank import load_reranker, rerank
from app.search import hit_from_row

BGE_DIR = Path("data/models/bge-small-en-v1.5")
BGE_INSTRUCTION = "Represent this sentence for searching relevant passages: "
BATCH = 32


class BgeSmall:
    """bge-small-en-v1.5 with onnxruntime: first-token pooling, then unit length."""

    def __init__(self) -> None:
        self.tokenizer = Tokenizer.from_file(str(BGE_DIR / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=512)
        self.tokenizer.enable_padding()
        self.session = onnxruntime.InferenceSession(
            str(BGE_DIR / "onnx" / "model.onnx"), providers=["CPUExecutionProvider"]
        )

    def __call__(self, texts):
        vectors = []
        for start in range(0, len(texts), BATCH):
            encoded = self.tokenizer.encode_batch(list(texts[start : start + BATCH]))
            feed = {
                "input_ids": np.array([e.ids for e in encoded], dtype=np.int64),
                "attention_mask": np.array([e.attention_mask for e in encoded], dtype=np.int64),
                "token_type_ids": np.array([e.type_ids for e in encoded], dtype=np.int64),
            }
            hidden = self.session.run(None, feed)[0][:, 0, :]  # the [CLS] token
            hidden = hidden / np.linalg.norm(hidden, axis=1, keepdims=True)
            vectors.extend(hidden.tolist())
        return vectors


class MiniLM:
    def __init__(self) -> None:
        self.function = DefaultEmbeddingFunction()

    def __call__(self, texts):
        return [list(map(float, v)) for v in self.function(list(texts))]


def build_chunk_list(settings):
    pdf = settings.pdf_path
    pages = [p for p in read_pages(pdf, page_indexes(settings, page_count(pdf))) if not p.failed]
    word_lists = build_word_lists(pages)
    pdf_hash = pdf_sha256(pdf)
    state, chunks = ContextState(), []
    for page in pages:
        chunks.extend(build_chunks(page, pdf_hash, settings, word_lists, state))
    return chunks


def build_collection(chunks, settings, embed, folder):
    client = chromadb.PersistentClient(
        path=str(folder), settings=ChromaSettings(anonymized_telemetry=False)
    )
    collection = client.get_or_create_collection(
        "trial", configuration={"hnsw": {"space": "cosine"}}
    )
    started = time.perf_counter()
    for start in range(0, len(chunks), 500):
        batch = chunks[start : start + 500]
        collection.upsert(
            ids=[c.id for c in batch],
            documents=[c.text for c in batch],
            embeddings=embed([c.context + c.text for c in batch]),
            metadatas=[chunk_metadata(c, settings) for c in batch],
        )
    return collection, time.perf_counter() - started


def retrieve(collection, embed, question, k, instruction=""):
    result = collection.query(
        query_embeddings=embed([instruction + question]),
        n_results=k,
        include=["documents", "metadatas", "distances"],
    )
    rows = zip(
        result["ids"][0],
        result["documents"][0],
        result["metadatas"][0],
        result["distances"][0],
        strict=True,
    )
    return [hit_from_row(*row) for row in rows]


def evaluate(collection, embed, instruction, reranker, answerable, others):
    strict = page_only = blind = in5 = in10 = in30 = 0
    wrong, right_scores = [], []
    for q in answerable:
        pool = retrieve(collection, embed, q.question, 30, instruction)
        right_rank = next((i + 1 for i, h in enumerate(pool) if hit_is_right(q, h)), None)
        in5 += right_rank is not None and right_rank <= 5
        in10 += right_rank is not None and right_rank <= 10
        in30 += right_rank is not None
        ranked = rerank(reranker, q.question, pool[:5])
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
        ranked = rerank(reranker, text, retrieve(collection, embed, text, 5, instruction))
        other[ident] = ranked[0].score if ranked else float("-inf")
    return {
        "strict": strict,
        "page_only": page_only,
        "blind": blind,
        "in5": in5,
        "in10": in10,
        "in30": in30,
        "wrong": wrong,
        "false": [i for i, s in other.items() if s >= 1.75],
        "top_other": max(other.values()),
        "min_right": min(right_scores) if right_scores else float("nan"),
    }


def main():
    settings = dataclasses.replace(load_settings(), scope=SCOPE)
    reranker = load_reranker(settings)
    if reranker is None or not (BGE_DIR / "onnx" / "model.onnx").exists():
        print("Need the re-ranker model and the downloaded bge-small model.")
        return 2
    scoped = [for_scope(q, SCOPE) for q in load_questions(QUESTIONS_PATH)]
    scoped = [q for q in scoped if q is not None and check_question(q.question).kind == OK]
    answerable = [q for q in scoped if q.category in ANSWER_CATEGORIES]
    others = [(q.id, q.question) for q in scoped if q.category == "unanswerable"]
    others += [(i, t) for i, t in load_offbook(OFFBOOK_PATH) if check_question(t).kind == OK]
    chunks = build_chunk_list(settings)
    n = len(answerable)
    print(f"{SCOPE}: {len(chunks)} chunks; {n} answerable, {len(others)} unanswerable/off-book")
    print(
        f"{'variant':<11}{'strict':>8}{'page only':>11}{'blind':>7}{'in top5':>9}{'top10':>7}"
        f"{'top30':>7}{'false@1.75':>12}{'top unans.':>12}{'min right':>11}{'index s':>9}"
    )
    runs = [
        ("minilm", MiniLM(), ""),
        ("bge", BgeSmall(), ""),
        ("bge+instr", None, BGE_INSTRUCTION),
    ]
    details, built = [], {}
    with tempfile.TemporaryDirectory() as tmp:
        for name, embed, instruction in runs:
            key = "bge" if name.startswith("bge") else name
            if key not in built:
                built[key] = (embed, *build_collection(chunks, settings, embed, Path(tmp) / key))
            embed, collection, seconds = built[key]
            r = evaluate(collection, embed, instruction, reranker, answerable, others)
            details.append((name, r))
            print(
                f"{name:<11}{r['strict']:>5}/{n:<2}{r['page_only']:>8}/{n:<2}{r['blind']:>4}/5"
                f"{r['in5']:>6}/{n:<2}{r['in10']:>4}/{n:<2}{r['in30']:>4}/{n:<2}"
                f"{len(r['false']):>9}{r['top_other']:>12.2f}{r['min_right']:>11.2f}{seconds:>9.0f}"
            )
    for name, r in details:
        print(f"{name}: wrong {r['wrong']}; false {r['false']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
