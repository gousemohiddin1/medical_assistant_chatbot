import chromadb
import numpy as np
from chromadb.config import Settings as ChromaSettings

from app.keyword import build_index, fuse, hybrid_search, tokens

IDS = ["a", "b", "c"]
DOCS = [
    "Edoxaban is given once daily for venous thrombosis.",
    "Heparin is given by infusion for venous thrombosis and thrombosis prophylaxis.",
    "Measles begins with fever cough and rash.",
]
METAS = [{"context": ""}, {"context": "Chapter 1. Blood > "}, {}]


def test_tokens_lowercase_and_drop_stop_words() -> None:
    assert tokens("What is the Dose of Heparin, 5000 units?") == [
        "dose",
        "heparin",
        "5000",
        "units",
    ]


def test_a_rare_exact_word_ranks_its_chunk_first() -> None:
    index = build_index(IDS, DOCS, METAS)
    assert index.top("edoxaban dose", 3)[0] == 0
    assert index.top("measles", 3) == [2]


def test_chunks_without_a_matching_word_are_left_out() -> None:
    index = build_index(IDS, DOCS, METAS)
    assert index.top("quantum", 3) == []
    assert np.all(index.scores("quantum") == 0)


def test_the_label_is_searched_too() -> None:
    index = build_index(IDS, DOCS, METAS)
    assert index.top("blood", 3) == [1]


def test_fuse_puts_a_chunk_in_both_lists_first() -> None:
    assert fuse(["x", "y", "z"], ["y", "q"])[0] == "y"
    assert set(fuse(["x"], ["q"])) == {"x", "q"}


def test_fuse_of_nothing_is_empty() -> None:
    assert fuse([], []) == []


def test_hybrid_search_includes_candidates_found_by_each_alternate_query(
    tmp_path, fake_embedder
) -> None:
    client = chromadb.PersistentClient(
        path=str(tmp_path / "chroma"), settings=ChromaSettings(anonymized_telemetry=False)
    )
    collection = client.create_collection(
        "multi_query_test",
        embedding_function=fake_embedder,
        configuration={"hnsw": {"space": "cosine"}},
    )
    metadata = [
        {
            "doc_name": "Test Book",
            "pdf_index": index,
            "page_label": str(index + 1),
            "chunk_no": 0,
            "continues_prev": False,
            "continues_next": False,
            "placeholders": "[]",
            "context": "",
        }
        for index in range(2)
    ]
    collection.upsert(
        ids=["rash", "edoxaban"],
        documents=["Measles causes a rash.", "Edoxaban treats venous thrombosis."],
        metadatas=metadata,
    )

    hits = hybrid_search(collection, "measles rash", 2, ["edoxaban thrombosis"])

    assert {hit.id for hit in hits} == {"rash", "edoxaban"}
