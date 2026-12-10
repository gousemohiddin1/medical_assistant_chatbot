import dataclasses
import json
from pathlib import Path

import chromadb
import pytest
from chromadb.config import Settings as ChromaSettings

from app.config import Settings, collection_name
from app.pool import SINGLE_QUERY_KEEP, build_pool

PDF_HASH = "cd" * 32
TEXTS = {
    "m1": "Measles begins with fever cough and a red rash on the face.",
    "m2": "Measles is prevented by vaccination in childhood.",
    "m3": "Measles complications include pneumonia and ear infection.",
    "g1": "Gout causes a painful swollen big toe joint.",
    "g2": "Gout is treated with colchicine or NSAIDs during an attack.",
    "g3": "Gout is prevented by allopurinol and a low purine diet.",
}


def meta(index: int) -> dict:
    return {
        "doc_name": "Test Book", "pdf_index": index, "page_label": str(index), "chunk_no": 0,
        "continues_prev": False, "continues_next": False, "placeholders": json.dumps([]),
    }  # fmt: skip


@pytest.fixture
def collection(settings: Settings, tmp_path: Path, fake_embedder) -> chromadb.Collection:
    client = chromadb.PersistentClient(
        path=str(tmp_path / "chroma"), settings=ChromaSettings(anonymized_telemetry=False)
    )
    made = client.create_collection(
        collection_name(settings, PDF_HASH),
        embedding_function=fake_embedder,
        configuration={"hnsw": {"space": "cosine"}},
    )
    made.upsert(
        ids=list(TEXTS),
        documents=list(TEXTS.values()),
        metadatas=[meta(i) for i in range(len(TEXTS))],
    )
    return made


def word_overlap_scorer(question: str, texts) -> list[float]:
    """A stand-in re-ranker: the number of question words found in the passage."""
    words = set(question.lower().split())
    return [float(len(words & set(text.lower().split()))) for text in texts]


def test_one_query_keeps_up_to_ten_passages(settings, collection) -> None:
    pool = build_pool(collection, word_overlap_scorer, settings, ["measles rash fever"], {})
    assert 1 <= len(pool) <= SINGLE_QUERY_KEEP
    assert pool[0].id == "m1"
    assert all(hit.score is not None for hit in pool)  # every passage was re-ranked


def test_two_queries_alternate_so_each_part_gets_its_best_passage_first(
    settings, collection
) -> None:
    pool = build_pool(
        collection, word_overlap_scorer, settings, ["measles rash fever", "gout toe joint"], {}
    )
    ids = [hit.id for hit in pool]
    assert ids[0] == "m1" and ids[1] == "g1"  # rank 1 of each part comes before rank 2 of either


def test_a_passage_found_by_two_queries_appears_once(settings, collection) -> None:
    pool = build_pool(
        collection, word_overlap_scorer, settings, ["measles rash fever", "measles fever rash"], {}
    )
    ids = [hit.id for hit in pool]
    assert len(ids) == len(set(ids))


def test_the_pool_is_cut_to_the_setting(settings, collection) -> None:
    small = dataclasses.replace(settings, reader_pool=3)
    pool = build_pool(collection, word_overlap_scorer, small, ["measles", "gout"], {})
    assert len(pool) <= 3


def test_each_query_keeps_at_most_the_per_query_count(settings, collection) -> None:
    few = dataclasses.replace(settings, reader_per_query=1)
    pool = build_pool(collection, word_overlap_scorer, few, ["measles rash", "gout toe"], {})
    assert [hit.id for hit in pool] == ["m1", "g1"]


def test_an_abbreviation_in_a_query_is_spelled_out_for_the_search(settings, collection) -> None:
    seen: list[str] = []

    def scorer(question: str, texts) -> list[float]:
        seen.append(question)
        return [1.0] * len(texts)

    build_pool(collection, scorer, settings, ["MS rash"], {"MS": "measles"})
    assert seen == ["measles rash"]


def test_expansion_can_be_turned_off(settings, collection) -> None:
    seen: list[str] = []

    def scorer(question: str, texts) -> list[float]:
        seen.append(question)
        return [1.0] * len(texts)

    off = dataclasses.replace(settings, expand=False)
    build_pool(collection, scorer, off, ["MS rash"], {"MS": "measles"})
    assert seen == ["MS rash"]
