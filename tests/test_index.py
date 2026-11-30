import dataclasses
import json
from pathlib import Path
from typing import ClassVar

import chromadb
import pytest
from chromadb.config import Settings as ChromaSettings

from app import index
from app.config import Settings, collection_name, pdf_sha256
from app.context import ContextState
from app.extract import (
    BOOK_TITLE,
    WATERMARK_NOTICE,
    Page,
    Placeholder,
    build_word_lists,
    load_cache,
)
from app.index import (
    Chunk,
    assign_placeholders,
    build_chunks,
    chunk_metadata,
    chunk_page,
    index_pdf,
    lift_placeholders,
    split_sentences,
    write_cache,
)
from tests.conftest import FakeEmbedder

PDF_HASH = "ab" * 32
ABBREVIATIONS = ("e.g.", "Dr.", "Fig.")
FAKE_EMAIL = "someone@example.test"
FAKE_WATERMARK = [
    FAKE_EMAIL,
    "ABCDEFGH1X",
    f"This file is meant for personal use by {FAKE_EMAIL} only.",
    WATERMARK_NOTICE,
    "",
]


def page(index: int, *body: str, label: str = "5") -> Page:
    footer = [BOOK_TITLE, "Chapter 3. Heart Disorders", label]
    return Page(index, label, "\n".join([*body, *footer, *FAKE_WATERMARK]))


@pytest.fixture
def small(settings: Settings, tmp_path: Path) -> Settings:
    """Settings that write under tmp_path, with a tiny fake PDF file."""
    pdf = tmp_path / "book.pdf"
    pdf.write_bytes(b"fake pdf bytes")
    return dataclasses.replace(
        settings,
        pdf_path=pdf,
        chroma_dir=tmp_path / "chroma",
        cache_dir=tmp_path / "cache",
        scope="full",
        excluded_ranges=(),
        chunk_min_chars=40,
        chunk_max_chars=120,
    )


@pytest.fixture
def client(tmp_path: Path) -> chromadb.ClientAPI:
    return chromadb.PersistentClient(
        path=str(tmp_path / "chroma"), settings=ChromaSettings(anonymized_telemetry=False)
    )


def use_pages(monkeypatch: pytest.MonkeyPatch, pages: list[Page]) -> None:
    monkeypatch.setattr(index, "page_count", lambda _path: len(pages))
    monkeypatch.setattr(index, "read_pages", lambda _path, indexes: (pages[i] for i in indexes))


# --- sentences --------------------------------------------------------------------------


def test_split_sentences_cuts_after_a_sentence_end_before_a_capital() -> None:
    text = "First one is here. Second one follows! Third? Fourth stays."
    assert split_sentences(text, ABBREVIATIONS) == [
        "First one is here.",
        "Second one follows!",
        "Third?",
        "Fourth stays.",
    ]


def test_split_sentences_does_not_cut_before_lowercase() -> None:
    assert split_sentences("It was 5 mg. then more.", ABBREVIATIONS) == ["It was 5 mg. then more."]


def test_split_sentences_does_not_cut_after_an_abbreviation() -> None:
    text = "Use a drug (e.g. Aspirin) daily. See Dr. Smith. Then Fig. Seven shows it."
    assert split_sentences(text, ABBREVIATIONS) == [
        "Use a drug (e.g. Aspirin) daily.",
        "See Dr. Smith.",
        "Then Fig. Seven shows it.",
    ]


def test_split_sentences_does_not_cut_directly_after_a_number() -> None:
    assert split_sentences("Give 5. Then rest.", ABBREVIATIONS) == ["Give 5. Then rest."]


def test_split_sentences_keeps_a_closing_bracket_with_its_sentence() -> None:
    assert split_sentences("It helps (see text.) Next one.", ABBREVIATIONS) == [
        "It helps (see text.)",
        "Next one.",
    ]


def test_split_sentences_makes_each_bullet_its_own_sentence() -> None:
    text = "Signs include: • Fever • Cough and chills • Rash. Then treat."
    assert split_sentences(text, ABBREVIATIONS) == [
        "Signs include:",
        "• Fever",
        "• Cough and chills",
        "• Rash.",
        "Then treat.",
    ]


def test_a_heading_stays_in_front_of_the_sentence_after_it() -> None:
    text = "Done with this part. Pregnant women: GERD matters. More text."
    assert split_sentences(text, ABBREVIATIONS) == [
        "Done with this part.",
        "Pregnant women: GERD matters.",
        "More text.",
    ]


def test_split_sentences_of_empty_text_is_empty() -> None:
    assert split_sentences("", ABBREVIATIONS) == []


# --- packing ----------------------------------------------------------------------------


def test_chunk_page_packs_sentences_up_to_the_maximum() -> None:
    text = "Aaaa aaaa. Bbbb bbbb. Cccc cccc. Dddd dddd."
    chunks = chunk_page(text, 22, ABBREVIATIONS)
    assert chunks == ["Aaaa aaaa. Bbbb bbbb.", "Cccc cccc. Dddd dddd."]
    assert all(len(c) <= 22 for c in chunks)


def test_chunk_page_keeps_the_text_in_order_and_verbatim() -> None:
    text = "One thing here. Two things there. Three more now. Four to go. Five at last."
    chunks = chunk_page(text, 35, ABBREVIATIONS)
    assert " ".join(chunks) == text


def test_chunk_page_keeps_a_long_sentence_whole() -> None:
    long_sentence = "Word " * 50 + "end."
    chunks = chunk_page(f"Short one. {long_sentence} Short two.", 60, ABBREVIATIONS)
    assert long_sentence in chunks
    assert chunks[0] == "Short one." and chunks[-1] == "Short two."


def test_chunk_page_of_one_short_sentence_is_one_chunk() -> None:
    assert chunk_page("Just this.", 800, ABBREVIATIONS) == ["Just this."]


def test_chunk_page_of_empty_text_is_empty() -> None:
    assert chunk_page("", 800, ABBREVIATIONS) == []


# --- placeholders -----------------------------------------------------------------------


def test_lift_placeholders_rejoins_a_sentence_around_the_placeholder() -> None:
    text, found = lift_placeholders(
        "It can induce tolerance [Table 127-3. Inhaled Steroids] and is indicated."
    )
    assert text == "It can induce tolerance and is indicated."
    assert found == [
        (len("It can induce tolerance"), Placeholder("Table", "127-3", "Inhaled Steroids"))
    ]


def test_lift_placeholders_between_sentences() -> None:
    text, found = lift_placeholders("End of one. [Fig. 4-1. A heart] Start of two.")
    assert text == "End of one. Start of two."
    assert found[0][1] == Placeholder("Figure", "4-1", "A heart")
    assert found[0][0] == len("End of one.")


def test_lift_placeholders_takes_a_cut_off_caption_at_the_page_end() -> None:
    text, found = lift_placeholders("Last words. [ Fig. 274-2. Level of growth based on age")
    assert text == "Last words."
    assert found[0][1].id == "274-2"


def test_lift_placeholders_finds_several_and_none() -> None:
    text, found = lift_placeholders("a [Table 1-1. X] b [Table 1-2. Y] c")
    assert text == "a b c" and [p.id for _, p in found] == ["1-1", "1-2"]
    assert lift_placeholders("no placeholder here") == ("no placeholder here", [])


def test_lift_placeholders_of_a_page_that_is_only_a_placeholder() -> None:
    text, found = lift_placeholders("[Table 9-9. Only a table]")
    assert text == "" and len(found) == 1


def test_assign_placeholders_puts_each_in_the_chunk_that_covers_its_position() -> None:
    text, lifted = lift_placeholders("Aaa bbb. Ccc ddd [Table 1-1. T] eee. Fff ggg.")
    chunks = chunk_page(text, 14, ABBREVIATIONS)
    owners = assign_placeholders(text, chunks, lifted)
    assert chunks == ["Aaa bbb.", "Ccc ddd eee.", "Fff ggg."]
    assert [len(o) for o in owners] == [0, 1, 0]


def test_assign_placeholders_with_no_chunks_drops_them() -> None:
    assert assign_placeholders("", [], [(0, Placeholder("Table", "1-1", "T"))]) == []


# --- one page ---------------------------------------------------------------------------


def test_build_chunks_makes_ids_labels_and_numbers(small: Settings) -> None:
    chunks = build_chunks(page(7, "Aaaa bbbb cccc dddd. " * 12), PDF_HASH, small)
    assert len(chunks) >= 2
    assert chunks[0].id == f"{PDF_HASH[:12]}:7:0"
    assert [c.chunk_no for c in chunks] == list(range(len(chunks)))
    assert {c.pdf_index for c in chunks} == {7} and {c.page_label for c in chunks} == {"5"}


def test_build_chunks_removes_the_watermark_and_the_footer(small: Settings) -> None:
    chunks = build_chunks(page(1, "A clean sentence."), PDF_HASH, small)
    assert [c.text for c in chunks] == ["A clean sentence."]


def test_build_chunks_of_an_empty_page_is_empty(small: Settings) -> None:
    assert build_chunks(page(1), PDF_HASH, small) == []


def test_build_chunks_of_a_failed_page_is_empty(small: Settings) -> None:
    assert build_chunks(Page(1, "", "", failed=True), PDF_HASH, small) == []


def test_build_chunks_of_a_page_with_one_short_sentence(small: Settings) -> None:
    (only,) = build_chunks(page(1, "Short."), PDF_HASH, small)
    assert only.text == "Short." and not only.continues_prev and not only.continues_next


def test_build_chunks_flags_page_edges(small: Settings) -> None:
    body = ["starts in lowercase and runs on. " + "Middle part is here. " * 10 + "It ends with"]
    chunks = build_chunks(page(1, *body), PDF_HASH, small)
    assert chunks[0].continues_prev is True
    assert chunks[-1].continues_next is True
    assert all(not c.continues_prev for c in chunks[1:])
    assert all(not c.continues_next for c in chunks[:-1])


def test_a_dose_at_the_end_of_a_page_is_flagged_as_continuing(small: Settings) -> None:
    (chunk,) = build_chunks(page(1, "Give the drug at a dose of 5 mg", "then"), PDF_HASH, small)
    assert chunk.continues_next is True


def test_a_split_word_at_a_page_end_stays_hyphenated_without_word_lists(small: Settings) -> None:
    (chunk,) = build_chunks(page(1, "The inflam-", "mation grew."), PDF_HASH, small)
    assert chunk.text == "The inflam-mation grew."


def test_a_split_word_is_joined_when_word_lists_know_it(small: Settings) -> None:
    pages = [page(1, "Chronic inflammation is common."), page(2, "The inflam-", "mation grew.")]
    lists = build_word_lists(pages)
    (chunk,) = build_chunks(pages[1], PDF_HASH, small, lists)
    assert chunk.text == "The inflammation grew."


def test_build_chunks_attaches_the_placeholder_to_its_chunk(small: Settings) -> None:
    body = ["Aaaa bbbb. [Table 5-5. Doses] Cccc dddd.", "Eeee ffff gggg hhhh iiii jjjj kkkk."]
    chunks = build_chunks(page(1, *body), PDF_HASH, small)
    with_table = [c for c in chunks if c.placeholders]
    assert len(with_table) == 1
    assert with_table[0].placeholders == (Placeholder("Table", "5-5", "Doses"),)
    assert all("[Table" not in c.text for c in chunks)


def test_chunk_metadata_holds_only_plain_values(small: Settings) -> None:
    chunk = Chunk("id", "t", 3, "9", 2, True, False, (Placeholder("Table", "1-1", "T"),))
    meta = chunk_metadata(chunk, small)
    assert meta["doc_name"] == small.doc_name and meta["chunk_no"] == 2
    assert meta["continues_prev"] is True and meta["pdf_index"] == 3
    assert json.loads(str(meta["placeholders"])) == [{"kind": "Table", "id": "1-1", "title": "T"}]
    assert all(isinstance(v, str | int | bool) for v in meta.values())


# --- the raw-page cache -----------------------------------------------------------------


def test_write_cache_strips_the_watermark_and_sorts(tmp_path: Path) -> None:
    path = tmp_path / "deep" / "pages.jsonl"
    write_cache([page(9, "nine"), page(2, "two")], path)
    cached = load_cache(path)
    assert list(cached) == [2, 9]
    assert FAKE_EMAIL not in path.read_text() and WATERMARK_NOTICE not in path.read_text()
    assert "two" in cached[2] and BOOK_TITLE in cached[2]


def test_write_cache_leaves_failed_pages_out_and_makes_no_temporary_file(tmp_path: Path) -> None:
    path = tmp_path / "pages.jsonl"
    write_cache([page(1, "one"), Page(2, "", "", failed=True)], path)
    assert list(load_cache(path)) == [1]
    assert [p.name for p in tmp_path.iterdir()] == ["pages.jsonl"]


def test_write_cache_of_no_pages_writes_an_empty_file(tmp_path: Path) -> None:
    path = tmp_path / "pages.jsonl"
    write_cache([], path)
    assert path.read_text() == "" and load_cache(path) == {}


# --- indexing ---------------------------------------------------------------------------


def make_pages() -> list[Page]:
    return [
        page(0, "First page sentence here. Another sentence follows.", label="1"),
        page(1, label="2"),
        Page(2, "", "", failed=True),
        page(3, "Aaaa bbbb cccc dddd eeee. " * 10 + "Done. [Table 2-2. Doses]", label="4"),
    ]


def test_index_pdf_writes_chunks_cache_and_report(
    small: Settings, client, fake_embedder, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_pages(monkeypatch, make_pages())
    report = index_pdf(small, client, fake_embedder)
    name = collection_name(small, pdf_sha256(small.pdf_path))
    assert report.collection == name
    assert (report.pages_read, report.pages_failed, report.pages_empty) == (3, 1, 1)
    assert report.chunks_written >= 3 and report.chunks_with_placeholders == 1
    collection = client.get_collection(name, embedding_function=fake_embedder)
    assert collection.count() == report.chunks_written
    stored = collection.get(include=["metadatas", "documents"])
    assert all(
        {"doc_name", "pdf_index", "page_label", "chunk_no", "placeholders"} <= set(m)
        for m in stored["metadatas"]
    )
    assert all("[Table" not in d for d in stored["documents"])
    assert sorted(load_cache(small.cache_dir / "pages_full.jsonl")) == [0, 1, 3]


def test_index_pdf_uses_cosine_distance(small, client, fake_embedder, monkeypatch) -> None:
    use_pages(monkeypatch, make_pages())
    index_pdf(small, client, fake_embedder)
    name = collection_name(small, pdf_sha256(small.pdf_path))
    config = client.get_collection(name, embedding_function=fake_embedder).configuration
    assert config["hnsw"]["space"] == "cosine"


def test_running_again_overwrites_instead_of_duplicating(
    small, client, fake_embedder, monkeypatch
) -> None:
    use_pages(monkeypatch, make_pages())
    first = index_pdf(small, client, fake_embedder)
    second = index_pdf(small, client, fake_embedder)
    collection = client.get_collection(first.collection, embedding_function=fake_embedder)
    assert first.chunks_written == second.chunks_written == collection.count()


def test_rebuild_deletes_the_old_chunks(small, client, fake_embedder, monkeypatch) -> None:
    use_pages(monkeypatch, make_pages())
    first = index_pdf(small, client, fake_embedder)
    collection = client.get_collection(first.collection, embedding_function=fake_embedder)
    collection.upsert(ids=["stale"], documents=["an old chunk"])
    index_pdf(small, client, fake_embedder)
    assert collection.count() == first.chunks_written + 1
    index_pdf(small, client, fake_embedder, rebuild=True)
    fresh = client.get_collection(first.collection, embedding_function=fake_embedder)
    assert fresh.count() == first.chunks_written


def test_other_collections_are_reported(small, client, fake_embedder, monkeypatch) -> None:
    use_pages(monkeypatch, make_pages())
    client.create_collection("merck19_full_deadbeef", embedding_function=fake_embedder)
    client.create_collection("unrelated_name", embedding_function=fake_embedder)
    report = index_pdf(small, client, fake_embedder)
    assert report.other_collections == ["merck19_full_deadbeef"]


def test_chunks_under_the_minimum_are_counted_except_the_last_on_a_page(
    small, client, fake_embedder, monkeypatch
) -> None:
    pages = [page(0, "Short one. " + "Long sentence here now. " * 7 + "Tail.", label="1")]
    use_pages(monkeypatch, pages)
    small = dataclasses.replace(small, chunk_min_chars=500, chunk_max_chars=60)
    report = index_pdf(small, client, fake_embedder)
    assert report.chunks_written >= 3
    assert report.chunks_under_min == report.chunks_written - 1


def test_the_other_scopes_cache_is_not_touched(
    small, client, fake_embedder, monkeypatch, tmp_path: Path
) -> None:
    use_pages(monkeypatch, make_pages())
    other = small.cache_dir / "pages_slice.jsonl"
    other.parent.mkdir(parents=True)
    other.write_text("keep me\n")
    index_pdf(small, client, fake_embedder)
    assert other.read_text() == "keep me\n"


def test_a_slice_run_indexes_only_the_slice_pages(
    small, client, fake_embedder, monkeypatch
) -> None:
    use_pages(monkeypatch, make_pages())
    sliced = dataclasses.replace(small, scope="slice", slice_ranges=((1, 1),))
    report = index_pdf(sliced, client, fake_embedder)
    assert report.pages_read == 1 and report.chunks_written >= 1
    assert list(load_cache(small.cache_dir / "pages_slice.jsonl")) == [0]


def test_index_pdf_without_the_pdf_gives_a_clear_error(small, client, fake_embedder) -> None:
    missing = dataclasses.replace(small, pdf_path=small.pdf_path.with_name("nope.pdf"))
    with pytest.raises(FileNotFoundError, match="PDF was not found"):
        index_pdf(missing, client, fake_embedder)


def test_main_reports_a_missing_pdf(small, monkeypatch, capsys) -> None:
    missing = dataclasses.replace(small, pdf_path=small.pdf_path.with_name("nope.pdf"))
    monkeypatch.setattr(index, "load_settings", lambda: missing)
    assert index.main([]) == 2
    assert "PDF was not found" in capsys.readouterr().out


def test_main_runs_the_index_and_prints_the_report(
    small, fake_embedder, monkeypatch, capsys
) -> None:
    use_pages(monkeypatch, make_pages())
    monkeypatch.setattr(index, "load_settings", lambda: small)
    monkeypatch.setattr(index, "DefaultEmbeddingFunction", lambda: fake_embedder)
    assert index.main(["--rebuild"]) == 0
    out = capsys.readouterr().out
    assert "scope: full" in out and "chunks_written:" in out and "pages_failed: 1" in out


# --- the chapter > disease > section label -----------------------------------------------


def labelled_page() -> Page:
    return page(
        4,
        "Opening sentence of the page.",
        "Gout",
        "Gout is a painful joint disease with sudden attacks.",
        "Treatment",
        "Treatment is with colchicine or an NSAID at the first sign.",
    )


def test_each_chunk_carries_its_label_and_the_text_stays_unlabelled(small: Settings) -> None:
    small = dataclasses.replace(small, chunk_max_chars=60)
    chunks = build_chunks(labelled_page(), PDF_HASH, small, None, ContextState())
    assert chunks[0].context == "Chapter 3. Heart Disorders: "
    assert chunks[-1].context == "Chapter 3. Heart Disorders > Gout > Treatment: "
    assert all("Chapter 3" not in c.text and ">" not in c.text for c in chunks)


def test_no_label_without_a_state_or_when_the_setting_is_off(small: Settings) -> None:
    chunks = build_chunks(labelled_page(), PDF_HASH, small)
    assert [c.context for c in chunks] == [""] * len(chunks)
    off = dataclasses.replace(small, context_prefix=False)
    chunks = build_chunks(labelled_page(), PDF_HASH, off, None, ContextState())
    assert [c.context for c in chunks] == [""] * len(chunks)


def test_the_chunk_text_is_the_same_with_and_without_the_label(small: Settings) -> None:
    with_label = build_chunks(labelled_page(), PDF_HASH, small, None, ContextState())
    without = build_chunks(labelled_page(), PDF_HASH, small)
    assert [c.text for c in with_label] == [c.text for c in without]
    assert [c.id for c in with_label] == [c.id for c in without]


def test_the_label_is_stored_in_the_metadata(small: Settings) -> None:
    chunk = Chunk("id", "text", 1, "5", 0, False, False, context="Chapter 3. X > Gout: ")
    assert chunk_metadata(chunk, small)["context"] == "Chapter 3. X > Gout: "
    assert chunk_metadata(Chunk("id", "text", 1, "5", 0, False, False), small)["context"] == ""


class RecordingEmbedder(FakeEmbedder):
    """The fake embedder, remembering every text it is asked to embed."""

    seen: ClassVar[list[str]] = []

    def __call__(self, input):
        RecordingEmbedder.seen = [*RecordingEmbedder.seen, *input]
        return super().__call__(input)


def test_the_embedder_reads_the_label_but_chroma_stores_the_text_alone(
    small, client, monkeypatch
) -> None:
    RecordingEmbedder.seen = []
    use_pages(monkeypatch, [labelled_page()])
    report = index_pdf(small, client, RecordingEmbedder())
    stored = client.get_collection(report.collection, embedding_function=RecordingEmbedder()).get(
        include=["documents", "metadatas"]
    )
    assert stored["documents"] and all("Chapter 3" not in d for d in stored["documents"])
    assert any(m["context"].startswith("Chapter 3. Heart Disorders") for m in stored["metadatas"])
    embedded = [t for t in RecordingEmbedder.seen if t.startswith("Chapter 3. Heart Disorders")]
    assert len(embedded) == len(stored["documents"])
    for document, meta in zip(stored["documents"], stored["metadatas"], strict=True):
        assert meta["context"] + document in embedded


def test_the_disease_carries_over_between_pages_while_indexing(small, client, monkeypatch) -> None:
    pages = [labelled_page(), page(5, "More about the same disease here.", label="6")]
    use_pages(monkeypatch, pages)
    report = index_pdf(small, client, FakeEmbedder())
    stored = client.get_collection(report.collection, embedding_function=FakeEmbedder()).get(
        where={"pdf_index": 5}, include=["metadatas"]
    )
    assert [m["context"] for m in stored["metadatas"]] == [
        "Chapter 3. Heart Disorders > Gout > Treatment: "
    ]
