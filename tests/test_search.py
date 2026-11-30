import dataclasses
import json
from pathlib import Path

import chromadb
import pytest
from chromadb.config import Settings as ChromaSettings

from app.config import Settings, collection_name
from app.extract import Placeholder
from app.search import Hit, hit_from_row, open_collection, search, within_cutoff

PDF_HASH = "cd" * 32

TEXTS = {
    "asthma": "Asthma is treated with inhaled corticosteroids and bronchodilators.",
    "stroke": "Stroke requires urgent imaging of the brain.",
    "pain": "Opioids relieve severe pain in dying patients.",
}


@pytest.fixture
def client(tmp_path: Path) -> chromadb.ClientAPI:
    return chromadb.PersistentClient(
        path=str(tmp_path / "chroma"), settings=ChromaSettings(anonymized_telemetry=False)
    )


def meta(index: int, label: str, placeholders: list[dict] | None = None) -> dict:
    return {
        "doc_name": "Test Book",
        "pdf_index": index,
        "page_label": label,
        "chunk_no": 0,
        "continues_prev": False,
        "continues_next": index == 1,
        "placeholders": json.dumps(placeholders or []),
    }


@pytest.fixture
def collection(settings: Settings, client, fake_embedder) -> chromadb.Collection:
    made = client.create_collection(
        collection_name(settings, PDF_HASH),
        embedding_function=fake_embedder,
        configuration={"hnsw": {"space": "cosine"}},
    )
    made.upsert(
        ids=["a", "b", "c"],
        documents=list(TEXTS.values()),
        metadatas=[
            meta(0, "1", [{"kind": "Table", "id": "5-1", "title": "Doses"}]),
            meta(1, "2"),
            meta(2, "3"),
        ],
    )
    return made


def hit(distance: float) -> Hit:
    return Hit("x", "t", "d", 0, "1", False, False, distance)


# --- open_collection --------------------------------------------------------------------


def test_open_collection_returns_the_named_collection(
    settings, client, fake_embedder, collection
) -> None:
    opened = open_collection(settings, PDF_HASH, client, fake_embedder)
    assert opened is not None and opened.count() == 3


def test_open_collection_is_none_when_nothing_was_built(settings, client, fake_embedder) -> None:
    assert open_collection(settings, PDF_HASH, client, fake_embedder) is None


def test_open_collection_is_none_for_an_empty_collection(settings, client, fake_embedder) -> None:
    client.create_collection(collection_name(settings, PDF_HASH), embedding_function=fake_embedder)
    assert open_collection(settings, PDF_HASH, client, fake_embedder) is None


def test_open_collection_ignores_a_collection_built_with_other_settings(
    settings, client, fake_embedder, collection
) -> None:
    changed = dataclasses.replace(settings, chunk_max_chars=700)
    assert open_collection(changed, PDF_HASH, client, fake_embedder) is None


# --- search -----------------------------------------------------------------------------


def test_search_returns_the_nearest_chunk_first_with_its_distance(collection) -> None:
    hits = search(collection, TEXTS["asthma"], top_k=3)
    assert hits[0].id == "a"
    assert hits[0].distance == pytest.approx(0.0, abs=1e-6)
    assert [h.distance for h in hits] == sorted(h.distance for h in hits)


def test_search_fills_every_field_of_a_hit(collection) -> None:
    first = search(collection, TEXTS["asthma"], top_k=1)[0]
    assert first.text == TEXTS["asthma"]
    assert (first.doc_name, first.pdf_index, first.page_label) == ("Test Book", 0, "1")
    assert first.continues_prev is False and first.continues_next is False
    assert first.placeholders == (Placeholder("Table", "5-1", "Doses"),)


def test_search_keeps_the_page_edge_flags(collection) -> None:
    hits = search(collection, TEXTS["stroke"], top_k=3)
    assert next(h for h in hits if h.id == "b").continues_next is True


def test_search_limits_the_number_of_hits(collection) -> None:
    assert len(search(collection, "pain", top_k=2)) == 2


def test_search_returns_fewer_hits_when_the_collection_is_smaller(collection) -> None:
    assert len(search(collection, "pain", top_k=10)) == 3


def test_search_applies_no_cutoff(collection) -> None:
    hits = search(collection, "an unrelated question about bread", top_k=3)
    assert len(hits) == 3 and all(h.distance > 0 for h in hits)


@pytest.mark.parametrize("question", ["", "   ", "\n"])
def test_search_of_a_blank_question_finds_nothing(collection, question: str) -> None:
    assert search(collection, question, top_k=3) == []


def test_search_with_top_k_below_one_finds_nothing(collection) -> None:
    assert search(collection, "pain", top_k=0) == []


def test_hit_from_row_decodes_the_stored_placeholders() -> None:
    row_meta = meta(4, "9", [{"kind": "Figure", "id": "2-2", "title": "A heart"}])
    result = hit_from_row("id1", "text", row_meta, 0.25)
    assert result == Hit(
        "id1",
        "text",
        "Test Book",
        4,
        "9",
        False,
        False,
        0.25,
        (Placeholder("Figure", "2-2", "A heart"),),
    )


# --- within_cutoff ----------------------------------------------------------------------


def test_within_cutoff_returns_the_first_hit_at_or_below_the_cutoff() -> None:
    hits = [hit(0.3), hit(0.5)]
    assert within_cutoff(hits, 0.6) is hits[0]
    assert within_cutoff(hits, 0.3) is hits[0]


def test_within_cutoff_is_none_above_the_cutoff() -> None:
    assert within_cutoff([hit(0.61)], 0.6) is None


def test_within_cutoff_is_none_for_no_hits() -> None:
    assert within_cutoff([], 0.6) is None


def test_within_cutoff_only_looks_at_the_first_hit() -> None:
    assert within_cutoff([hit(0.9), hit(0.1)], 0.6) is None


# --- within_score -----------------------------------------------------------------------


def scored(score: float | None) -> Hit:
    return dataclasses.replace(Hit("x", "t", "d", 0, "1", False, False, 0.9), score=score)


def test_within_score_accepts_a_score_at_or_above_the_cutoff() -> None:
    from app.search import within_score

    assert within_score([scored(2.0)], 2.0) is not None
    assert within_score([scored(1.99)], 2.0) is None
    assert within_score([scored(5.0), scored(0.1)], 2.0).score == 5.0


def test_within_score_needs_a_score_and_a_hit() -> None:
    from app.search import within_score

    assert within_score([scored(None)], 2.0) is None
    assert within_score([], 2.0) is None


def test_hit_from_row_reads_the_label_and_search_text_puts_it_before_the_text() -> None:
    row_meta = {
        "doc_name": "Book",
        "pdf_index": 3,
        "page_label": "4",
        "continues_prev": False,
        "continues_next": False,
        "placeholders": "[]",
        "context": "Chapter 2. A > Gout: ",
    }
    hit = hit_from_row("id1", "Gout is painful.", row_meta, 0.25)
    assert hit.context == "Chapter 2. A > Gout: "
    assert hit.text == "Gout is painful."
    assert hit.search_text == "Chapter 2. A > Gout: Gout is painful."


def test_a_row_stored_without_a_label_has_an_empty_one() -> None:
    row_meta = {
        "doc_name": "Book",
        "pdf_index": 3,
        "page_label": "4",
        "continues_prev": False,
        "continues_next": False,
        "placeholders": "[]",
    }
    hit = hit_from_row("id1", "Plain text.", row_meta, 0.25)
    assert hit.context == "" and hit.search_text == "Plain text."
