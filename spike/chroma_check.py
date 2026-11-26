"""Phase 1, step 7: how Chroma behaves (version, cosine, upsert, batch size, telemetry, fake embedder).

Throwaway measurement script. Run from the repository root:
    .venv/bin/python spike/chroma_check.py

It builds small test collections under data/cache/spike/chroma_test (git-ignored) and
deletes them first, so every run starts clean. It prints facts and judges nothing.
"""

import collections
import json
import shutil

import chromadb
from chromadb import Documents, EmbeddingFunction, Embeddings
from chromadb.config import Settings
from chunker import chunk_page
from cleanup import build_word_lists, join_lines, page_lines
from common import CACHE_DIR, LABELS_PATH, load_pages, sample_indexes

TEST_DIR = CACHE_DIR / "chroma_test"
VECTORS = {
    "north": [1.0, 0.0, 0.0],
    "north again": [1.0, 0.0, 0.0],
    "east": [0.0, 1.0, 0.0],
    "south": [-1.0, 0.0, 0.0],
}
QUERIES = (
    "What drugs are used for aspirin-sensitive asthma?",
    "What is epinephrine used for in cardiac arrest?",
    "How is atropine used for asystole?",
    "What is the treatment of lupus nephritis?",
    "How do I bake sourdough bread?",
)
BODY_LIMIT = 3600


class FakeEmbedder(EmbeddingFunction[Documents]):
    """Looks a text up in a small table of vectors: no model, no download."""

    def __init__(self) -> None:
        pass

    def __call__(self, input: Documents) -> Embeddings:
        return [VECTORS[text] for text in input]

    @staticmethod
    def name() -> str:
        return "spike-fake"

    def get_config(self) -> dict:
        return {}

    @staticmethod
    def build_from_config(config: dict) -> "FakeEmbedder":
        return FakeEmbedder()


def new_client() -> chromadb.ClientAPI:
    shutil.rmtree(TEST_DIR, ignore_errors=True)
    return chromadb.PersistentClient(
        path=str(TEST_DIR), settings=Settings(anonymized_telemetry=False)
    )


def facts(client: chromadb.ClientAPI) -> None:
    print(f"chromadb version: {chromadb.__version__}")
    print(f"max batch size: {client.get_max_batch_size()}")
    print(f"anonymized_telemetry setting: {client.get_settings().anonymized_telemetry}")
    default = client.create_collection(
        "default_space", embedding_function=FakeEmbedder()
    )
    print(f"default distance setting: {default.configuration}")
    cosine = client.create_collection(
        "cosine_space",
        embedding_function=FakeEmbedder(),
        configuration={"hnsw": {"space": "cosine"}},
    )
    print(f"cosine collection configuration: {cosine.configuration}")


def cosine_and_upsert(client: chromadb.ClientAPI) -> None:
    coll = client.get_collection("cosine_space", embedding_function=FakeEmbedder())
    coll.upsert(ids=["a", "b", "c"], documents=["north", "east", "south"])
    result = coll.query(query_texts=["north"], n_results=3)
    print(
        f"distances to 'north' (cosine: same 0, at right angle 1, opposite 2): "
        f"{dict(zip(result['ids'][0], [round(d, 3) for d in result['distances'][0]], strict=True))}"
    )
    coll.upsert(ids=["a"], documents=["north again"])
    coll.upsert(ids=["a"], documents=["north again"])
    stored = coll.get(ids=["a"])
    print(
        f"after upserting id 'a' three times: count {coll.count()} (expected 3); "
        f"text now {stored['documents']}"
    )


def batch_limit(client: chromadb.ClientAPI) -> None:
    limit = client.get_max_batch_size()
    coll = client.get_or_create_collection(
        "batch_test", embedding_function=FakeEmbedder()
    )
    try:
        coll.upsert(
            ids=[f"x{i}" for i in range(limit + 1)], documents=["north"] * (limit + 1)
        )
        print(f"a batch of {limit + 1} was accepted")
    except Exception as err:  # noqa: BLE001 - measurement: print whatever Chroma says
        print(
            f"a batch of {limit + 1} was rejected: {type(err).__name__}: {str(err)[:100]}"
        )
    coll.upsert(ids=[f"y{i}" for i in range(limit)], documents=["north"] * limit)
    print(f"a batch of exactly {limit} was accepted; count {coll.count()}")


def sample_chunks() -> list[dict]:
    pages = load_pages()
    all_lines = [page_lines(p) for p in pages]
    words, compounds = build_word_lists(all_lines)
    labels = json.loads(LABELS_PATH.read_text())
    wanted = sorted(
        set(sample_indexes(len(pages)))
        | set(labels["dose_pages"])
        | set(labels["table_pages"])
    )
    chunks = []
    for i in wanted:
        label = pages[i]["label"]
        if not label.isdigit() or int(label) >= BODY_LIMIT:
            continue
        text = join_lines(all_lines[i], words, compounds, collections.Counter())
        for n, chunk in enumerate(chunk_page(text, 800) if text else []):
            chunks.append({"id": f"{i}:{n}", "text": chunk["text"], "label": label})
    return chunks


def real_queries(client: chromadb.ClientAPI) -> None:
    from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

    chunks = sample_chunks()
    coll = client.create_collection(
        "real_sample",
        embedding_function=DefaultEmbeddingFunction(),
        configuration={"hnsw": {"space": "cosine"}},
    )
    coll.upsert(
        ids=[c["id"] for c in chunks],
        documents=[c["text"] for c in chunks],
        metadatas=[{"label": c["label"]} for c in chunks],
    )
    print(
        f"\nreal embedder, {coll.count()} chunks from the sample, dose and table pages"
    )
    for query in QUERIES:
        res = coll.query(query_texts=[query], n_results=3)
        print(f"\nQ: {query}")
        for doc, dist, meta in zip(
            res["documents"][0], res["distances"][0], res["metadatas"][0], strict=True
        ):
            print(f"   {dist:.3f}  p.{meta['label']}: {doc[:70]}...")


def main() -> int:
    client = new_client()
    facts(client)
    cosine_and_upsert(client)
    batch_limit(client)
    real_queries(client)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
