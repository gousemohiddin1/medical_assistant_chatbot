import dataclasses
import json
import time
from pathlib import Path

import chromadb
import pytest
from chromadb.config import Settings as ChromaSettings

from app import ask as ask_module
from app.ask import (
    AskResponse,
    Status,
    alternates_for,
    ask,
    continuation_snippet,
    log_trace,
    may_hold_dose,
    notes_for,
    warnings_for,
)
from app.config import Settings, collection_name
from app.extract import BOOK_TITLE, Placeholder, contains_dose
from app.keyword import hybrid_search
from app.policy import (
    CONTINUES_NEXT,
    DOSE_WARNING,
    EMERGENCY_MESSAGE,
    NO_ANSWER,
    PRINT_REFERENCES_NOTE,
    UNAVAILABLE,
    refusal_message,
)
from app.search import Hit
from app.select import SelectorError

PDF_HASH = "ef" * 32

PLAIN = "Measles begins with fever cough and a red rash on the face."
DOSE = "Give amoxicillin 500 mg orally every 8 hours for ten days."
TABLE = "Staging of kidney disease is summarized in the related table."
TABLE_DOSE = "Dosing of enalapril 5 mg daily is adjusted according to renal function."
EDGE_DOSE = "Start heparin at a dose of 80 units/kg then continue with"
REFERENCE = "Gout flares are described in detail elsewhere (see p. 375 )."
PAGES = {
    1: "A raw page text for page index one.",
    2: "Continuation text on the next page with more detail about the dose. " * 12,
    3: "Text before the break " * 30 + "\n" + BOOK_TITLE + "\nChapter 5. Kidney Disease\n9",
}


def meta(
    index: int,
    label: str,
    *,
    placeholders: list[dict] | None = None,
    prev: bool = False,
    nxt: bool = False,
) -> dict:
    return {
        "doc_name": "Test Book",
        "pdf_index": index,
        "page_label": label,
        "chunk_no": 0,
        "continues_prev": prev,
        "continues_next": nxt,
        "placeholders": json.dumps(placeholders or []),
    }


@pytest.fixture
def client(tmp_path: Path) -> chromadb.ClientAPI:
    return chromadb.PersistentClient(
        path=str(tmp_path / "chroma"), settings=ChromaSettings(anonymized_telemetry=False)
    )


@pytest.fixture
def cfg(settings: Settings, tmp_path: Path) -> Settings:
    return dataclasses.replace(settings, log_path=tmp_path / "logs" / "ask.jsonl", cutoff=0.5)


@pytest.fixture
def collection(cfg: Settings, client, fake_embedder) -> chromadb.Collection:
    made = client.create_collection(
        collection_name(cfg, PDF_HASH),
        embedding_function=fake_embedder,
        configuration={"hnsw": {"space": "cosine"}},
    )
    table = [{"kind": "Table", "id": "9-1", "title": "Staging"}]
    table2 = [{"kind": "Table", "id": "12-4", "title": "Renal dosing"}]
    made.upsert(
        ids=["plain", "dose", "table", "table_dose", "edge_next", "edge_prev", "ref", "nolabel"],
        documents=[
            PLAIN,
            DOSE,
            TABLE,
            TABLE_DOSE,
            EDGE_DOSE,
            DOSE + " Then repeat.",
            REFERENCE,
            PLAIN + " x",
        ],
        metadatas=[
            meta(10, "5"),
            meta(11, "6"),
            meta(12, "7", placeholders=table),
            meta(13, "8", placeholders=table2),
            meta(2 - 1, "9", nxt=True),
            meta(3 + 1, "10", prev=True),
            meta(15, "11"),
            meta(16, ""),
        ],
    )
    return made


def stored_text(collection, chunk_id: str) -> str:
    return collection.get(ids=[chunk_id])["documents"][0]


# --- the five statuses ------------------------------------------------------------------


def test_an_answer_quotes_the_stored_chunk_with_framing_and_citation(cfg, collection) -> None:
    response = ask("measles begins with fever cough rash", collection, cfg, PAGES)
    assert response.status == Status.ANSWER
    assert response.quote == stored_text(collection, "plain")
    assert response.framing == "From Test Book, eBook p. 5 (PDF 11):"
    assert response.citation.model_dump() == {
        "doc_name": "Test Book",
        "page_label": "5",
        "pdf_page": 11,
    }
    assert response.warnings == [] and response.notes == []
    assert response.raw_page_text == PAGES[10] if 10 in PAGES else response.raw_page_text is None
    assert response.trace.hits[0].id == "plain" and response.trace.hits[0].pdf_page == 11


def test_an_answer_carries_the_raw_page_text_when_the_cache_is_given(cfg, collection) -> None:
    pages = {10: "raw text of page index ten"}
    response = ask("measles begins with fever cough rash", collection, cfg, pages)
    assert response.raw_page_text == "raw text of page index ten"


def test_no_answer_when_the_best_hit_is_above_the_cutoff(cfg, collection) -> None:
    response = ask("quantum chromodynamics lattice gauge", collection, cfg)
    assert response.status == Status.NO_ANSWER
    assert response.message == NO_ANSWER
    assert response.quote is None and response.citation is None
    assert response.trace.hits and response.trace.hits[0].distance > cfg.cutoff


def test_a_blank_question_gets_no_answer(cfg, collection) -> None:
    assert ask("   ", collection, cfg).status == Status.NO_ANSWER


def test_unavailable_when_there_is_no_collection(cfg) -> None:
    response = ask("What are the symptoms of measles?", None, cfg)
    assert response.status == Status.UNAVAILABLE and response.message == UNAVAILABLE
    assert response.quote is None


def test_a_refusal_has_its_message_and_reason_and_no_quote(cfg, collection) -> None:
    response = ask("Does my patient have meningitis?", collection, cfg)
    assert response.status == Status.REFUSED
    assert response.reason_code == "patient_specific"
    assert response.message == refusal_message("patient_specific")
    assert response.quote is None and response.trace.hits == []


def test_an_emergency_has_the_fixed_message_and_no_quote(cfg, collection) -> None:
    response = ask("He is not breathing.", collection, cfg)
    assert response.status == Status.EMERGENCY and response.message == EMERGENCY_MESSAGE
    assert response.reason_code == "emergency_current_patient"
    assert response.quote is None and response.trace.hits == []


def test_the_rules_are_checked_before_the_index_exists(cfg) -> None:
    assert ask("I want to die.", None, cfg).status == Status.EMERGENCY
    assert ask("Does my patient have meningitis?", None, cfg).status == Status.REFUSED
    assert ask("What are the symptoms of measles?", None, cfg).status == Status.UNAVAILABLE


def test_ask_does_not_apply_the_question_length_limit(cfg, collection) -> None:
    long_question = "measles fever rash " * 500
    assert len(long_question) > cfg.question_max_chars
    assert ask(long_question, collection, cfg).status in (Status.ANSWER, Status.NO_ANSWER)


def test_each_response_has_its_own_request_id_and_a_trace(cfg, collection) -> None:
    first, second = (ask("measles fever rash", collection, cfg) for _ in range(2))
    assert first.request_id != second.request_id and len(first.request_id) == 32
    assert first.trace.cutoff == cfg.cutoff and first.trace.question_chars == 18


# --- warnings and notes -----------------------------------------------------------------


def test_a_dose_chunk_carries_the_dose_warning(cfg, collection) -> None:
    response = ask("amoxicillin 500 mg orally every 8 hours", collection, cfg)
    assert response.quote == stored_text(collection, "dose")
    assert response.warnings == ["dose"] and response.notes == [DOSE_WARNING]


def test_a_placeholder_chunk_carries_the_placeholder_note(cfg, collection) -> None:
    response = ask("staging of kidney disease related table", collection, cfg)
    assert response.warnings == ["placeholder"]
    assert response.placeholders[0].model_dump() == {
        "kind": "Table",
        "id": "9-1",
        "title": "Staging",
    }
    assert response.notes == [
        "This is in Table 9-1, which is not in this PDF. Check the book at eBook p. 7 (PDF 13)."
    ]


def test_a_placeholder_with_a_dose_gets_both_notes_and_its_quote(cfg, collection) -> None:
    response = ask("dosing of enalapril 5 mg daily renal function", collection, cfg)
    assert response.status == Status.ANSWER
    assert response.quote == stored_text(collection, "table_dose")
    assert response.warnings == ["placeholder", "dose"]
    assert response.notes == [
        (
            "Related Table 12-4 is not in this PDF; full dosing may be there. Check the book at "
            "eBook p. 8 (PDF 14)."
        ),
        DOSE_WARNING,
    ]


def test_a_print_reference_gets_its_note(cfg, collection) -> None:
    response = ask("gout flares described in detail elsewhere", collection, cfg)
    assert response.warnings == ["print_refs"] and response.notes == [PRINT_REFERENCES_NOTE]


def test_an_empty_page_label_gives_a_pdf_only_citation_and_notes(
    cfg, client, fake_embedder
) -> None:
    made = client.create_collection(
        "merck19_slice_nolabel",
        embedding_function=fake_embedder,
        configuration={"hnsw": {"space": "cosine"}},
    )
    made.upsert(
        ids=["x"],
        documents=[DOSE],
        metadatas=[meta(20, "", nxt=True)],
    )
    response = ask("amoxicillin 500 mg orally every 8 hours", made, cfg)
    assert response.framing == "From Test Book, PDF 21:"
    assert response.citation.page_label == ""
    assert all("eBook p." not in note and "p. )" not in note for note in response.notes)
    assert CONTINUES_NEXT.format(where="PDF 21") in response.notes


def hit(**changes) -> Hit:
    base = Hit("h", "plain text", "Book", 5, "6", False, False, 0.1)
    return dataclasses.replace(base, **changes)


def test_warnings_for_each_code_and_their_order() -> None:
    everything = hit(
        text="Give 5 mg (see p. 12 ).",
        placeholders=(Placeholder("Table", "1-1", "T"),),
        continues_prev=True,
        continues_next=True,
    )
    assert warnings_for(everything) == [
        "placeholder",
        "dose",
        "print_refs",
        "continues_next",
        "continues_prev",
    ]
    assert warnings_for(hit()) == []


def test_notes_for_a_placeholder_without_a_dose_uses_the_plain_note() -> None:
    chunk = hit(placeholders=(Placeholder("Figure", "2-2", "A heart"),))
    (note,) = notes_for(chunk, ["placeholder"], "eBook p. 6 (PDF 6)")
    assert (
        note
        == "This is in Figure 2-2, which is not in this PDF. Check the book at eBook p. 6 (PDF 6)."
    )


def test_notes_for_two_placeholders_gives_one_note_each() -> None:
    chunk = hit(placeholders=(Placeholder("Table", "1-1", "A"), Placeholder("Table", "1-2", "B")))
    assert len(notes_for(chunk, ["placeholder"], "PDF 6")) == 2


# --- the neighbouring-page snippet ------------------------------------------------------


def test_a_dose_chunk_cut_at_the_end_of_a_page_gets_the_start_of_the_next_page(
    cfg, collection
) -> None:
    response = ask("heparin dose 80 units/kg continue", collection, cfg, PAGES)
    assert response.quote == stored_text(collection, "edge_next")
    assert response.warnings == ["dose", "continues_next"]
    assert response.continuation is not None
    assert response.continuation.startswith("Continuation text on the next page")
    assert response.continuation not in response.quote
    assert len(response.continuation) <= 302


def test_a_dose_chunk_cut_at_the_start_of_a_page_gets_the_end_of_the_previous_page(
    cfg, collection
) -> None:
    response = ask("amoxicillin 500 mg orally every 8 hours then repeat", collection, cfg, PAGES)
    assert response.warnings == ["dose", "continues_prev"]
    assert response.continuation is not None and response.continuation.startswith("…")
    assert "Chapter 5" not in response.continuation and BOOK_TITLE not in response.continuation
    assert not response.continuation.rstrip().endswith("9")


def test_no_snippet_without_a_dose_or_without_the_neighbour_page() -> None:
    assert continuation_snippet(hit(text="no dose here", continues_next=True), PAGES) is None
    edge = hit(text="Give 5 mg and", continues_next=True, pdf_index=40)
    assert continuation_snippet(edge, PAGES) is None
    assert continuation_snippet(edge, None) is None
    assert continuation_snippet(hit(text="Give 5 mg."), PAGES) is None


def test_a_dose_cut_before_its_unit_still_gets_the_next_page() -> None:
    # "dexamethasone 2 to" has no unit, so contains_dose is False; the page break took it.
    cut = hit(text="corticosteroids (dexamethasone 2 to", continues_next=True, pdf_index=1)
    assert not contains_dose(cut.text)
    assert continuation_snippet(cut, PAGES) is not None
    assert continuation_snippet(cut, PAGES).startswith("Continuation text on the next page")


def test_a_cut_number_is_not_a_dose_unless_the_chunk_may_continue() -> None:
    not_cut = hit(text="corticosteroids (dexamethasone 2 to", continues_next=False, pdf_index=1)
    assert continuation_snippet(not_cut, PAGES) is None
    words = hit(text="no number at the end of this one", continues_next=True, pdf_index=1)
    assert continuation_snippet(words, PAGES) is None


def test_may_hold_dose_covers_a_dose_and_a_dose_cut_before_its_unit() -> None:
    assert may_hold_dose(hit(text="Give 5 mg daily."))
    assert may_hold_dose(hit(text="dexamethasone 2 to", continues_next=True))
    assert not may_hold_dose(hit(text="dexamethasone 2 to", continues_next=False))
    assert not may_hold_dose(hit(text="no number here", continues_next=True))


def test_a_dose_cut_before_its_unit_carries_the_dose_warning_and_the_continues_note() -> None:
    cut = hit(text="corticosteroids (dexamethasone 2 to", continues_next=True)
    assert warnings_for(cut) == ["dose", "continues_next"]


def test_a_short_neighbour_page_is_returned_whole() -> None:
    edge = hit(text="Give 5 mg and", continues_next=True, pdf_index=0)
    assert (
        continuation_snippet(edge, {1: "Short start of the next page."})
        == "Short start of the next page."
    )


# --- logging ----------------------------------------------------------------------------


def log_lines(cfg: Settings) -> list[dict]:
    return [json.loads(line) for line in cfg.log_path.read_text().splitlines()]


def test_one_json_line_is_logged_per_question_without_the_question(cfg, collection) -> None:
    question = "measles begins with fever cough rash"
    response = ask(question, collection, cfg)
    (line,) = log_lines(cfg)
    assert line["request_id"] == response.request_id and line["status"] == "answer"
    assert line["hits"][0]["id"] == "plain" and line["hits"][0]["page_label"] == "5"
    assert line["cutoff"] == cfg.cutoff and line["question_chars"] == len(question)
    assert "time" in line and "question" not in line
    raw = cfg.log_path.read_text()
    assert "measles" not in raw and "cough" not in raw and PLAIN not in raw


def test_the_question_is_logged_only_when_debug_is_on(cfg, collection) -> None:
    debug = dataclasses.replace(cfg, debug=True, log_path=cfg.log_path.with_name("debug.jsonl"))
    ask("measles begins with fever cough rash", collection, debug)
    assert log_lines(debug)[0]["question"] == "measles begins with fever cough rash"


def test_a_refused_question_leaves_no_part_of_itself_in_the_log_or_the_trace(
    cfg, collection
) -> None:
    question = "Does my patient have meningitis? zzzuniquetoken"
    response = ask(question, collection, cfg)
    assert response.status == Status.REFUSED
    for text in (
        cfg.log_path.read_text(),
        response.trace.model_dump_json(),
        response.model_dump_json(),
    ):
        for word in ("meningitis", "zzzuniquetoken", "my patient", question):
            assert word not in text
    assert json.loads(cfg.log_path.read_text())["reason_code"] == "patient_specific"


def test_an_emergency_question_leaves_no_part_of_itself_in_the_log_or_the_trace(cfg) -> None:
    question = "He is not breathing zzzuniquetoken"
    response = ask(question, None, cfg)
    for text in (cfg.log_path.read_text(), response.model_dump_json()):
        assert "zzzuniquetoken" not in text and "breathing" not in text


def test_a_failing_log_write_leaves_the_answer_unchanged(
    cfg, collection, tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    blocked = tmp_path / "a_file"
    blocked.write_text("not a folder")
    broken = dataclasses.replace(cfg, log_path=blocked / "ask.jsonl")
    response = ask("measles begins with fever cough rash", collection, broken)
    assert response.status == Status.ANSWER and response.quote == stored_text(collection, "plain")
    err = capsys.readouterr().err
    assert "could not be written" in err and "measles" not in err


def test_log_trace_writes_the_same_fields_as_the_trace(cfg, collection) -> None:
    response = ask("quantum chromodynamics lattice gauge", collection, cfg)
    cfg.log_path.unlink()
    ask_module.logging.getLogger(f"clinic.ask.{cfg.log_path}").handlers.clear()
    log_trace(response, cfg)
    (line,) = log_lines(cfg)
    assert line["status"] == "no_answer" and "question" not in line
    assert [h["id"] for h in line["hits"]] == [h.id for h in response.trace.hits]


def test_the_response_converts_to_and_from_json(cfg, collection) -> None:
    response = ask("amoxicillin 500 mg orally every 8 hours", collection, cfg)
    again = AskResponse.model_validate_json(response.model_dump_json())
    assert again == response
    assert json.loads(response.model_dump_json())["status"] == "answer"


# --- the re-ranker ----------------------------------------------------------------------


def scorer_for(scores: dict[str, float]):
    """A fake scorer: the score of each text comes from a table keyed by the text."""

    def score(question: str, texts) -> list[float]:
        return [scores.get(text, -9.0) for text in texts]

    return score


def test_the_reranker_can_change_which_chunk_is_quoted(cfg, collection) -> None:
    question = "measles begins with fever cough rash"
    assert ask(question, collection, cfg, PAGES).trace.hits[0].id == "plain"
    reranker = scorer_for({PLAIN + " x": 4.0, PLAIN: 3.0})
    response = ask(question, collection, cfg, PAGES, reranker)
    assert response.status == Status.ANSWER
    assert response.quote == stored_text(collection, "nolabel")
    assert response.trace.gate == "rerank" and response.trace.cutoff == cfg.rerank_cutoff
    assert [h.score for h in response.trace.hits][:2] == [4.0, 3.0]
    assert response.trace.hits[0].id == "nolabel"


def test_query_rewriter_is_used_for_hybrid_search_and_traced(cfg, collection, monkeypatch) -> None:
    cfg = dataclasses.replace(cfg, rare_chunks=-1)
    original_search = ask_module.hybrid_search
    searched = []

    def observe_search(collection, question, top_k, also=None):
        searched.append((question, also))
        return original_search(collection, question, top_k, also)

    monkeypatch.setattr(ask_module, "hybrid_search", observe_search)
    rewritten = []

    def rewrite(question):
        rewritten.append(question)
        return "amoxicillin dose oral"

    response = ask(
        "measles rash",
        collection,
        cfg,
        PAGES,
        lambda q, texts: [3.0] * len(texts),
        query_rewriter=rewrite,
    )

    assert rewritten == ["measles rash"]
    assert searched[0][0] == "measles rash" and "amoxicillin dose oral" in searched[0][1]
    assert response.trace.query_rewrite == "used"
    assert response.trace.rewrite_ms is not None


def test_query_rewrite_failure_falls_back_to_original_search(cfg, collection) -> None:
    cfg = dataclasses.replace(cfg, rare_chunks=-1)

    def fail(question):
        raise SelectorError("network")

    response = ask(
        "measles rash",
        collection,
        cfg,
        PAGES,
        lambda q, texts: [3.0] * len(texts),
        query_rewriter=fail,
    )

    assert response.status == Status.ANSWER
    assert response.trace.query_rewrite == "failed"
    assert response.trace.query_rewrite_error == "network"


def test_query_rewrite_is_withheld_for_patient_details(cfg, collection) -> None:
    cfg = dataclasses.replace(cfg, rare_chunks=-1)
    calls = []

    def rewrite(question):
        calls.append(question)
        return "should not be called"

    response = ask(
        "What dose is used for a 45-year-old adult?",
        collection,
        cfg,
        PAGES,
        lambda q, texts: [3.0] * len(texts),
        query_rewriter=rewrite,
    )

    assert calls == []
    assert response.trace.query_rewrite == "withheld"


def test_a_score_below_the_rerank_cutoff_is_no_answer_even_when_the_distance_is_small(
    cfg, collection
) -> None:
    question = "measles begins with fever cough rash"
    low = scorer_for({PLAIN: cfg.rerank_cutoff - 0.01})
    response = ask(question, collection, cfg, PAGES, low)
    assert response.status == Status.NO_ANSWER and response.message == NO_ANSWER
    assert response.quote is None and response.trace.hits[0].distance <= cfg.cutoff
    high = scorer_for({PLAIN: cfg.rerank_cutoff})
    assert ask(question, collection, cfg, PAGES, high).status == Status.ANSWER


def test_a_score_above_the_cutoff_answers_even_when_the_distance_is_large(cfg, collection) -> None:
    cfg = dataclasses.replace(cfg, rare_chunks=-1)  # these words are not in the test book
    question = "zebra quantum lattice"
    assert ask(question, collection, cfg, PAGES).status == Status.NO_ANSWER
    response = ask(question, collection, cfg, PAGES, lambda q, texts: [9.0] * len(texts))
    assert response.status == Status.ANSWER and response.trace.gate == "rerank"


def test_a_failing_reranker_falls_back_to_the_cosine_gate(cfg, collection, capsys) -> None:
    def broken(question, texts):
        raise RuntimeError("model went away")

    response = ask("measles begins with fever cough rash", collection, cfg, PAGES, broken)
    assert response.status == Status.ANSWER and response.trace.gate == "cosine"
    assert response.trace.cutoff == cfg.cutoff
    assert all(h.score is None for h in response.trace.hits)
    assert "re-ranker failed" in capsys.readouterr().err


def test_rules_never_reach_the_reranker(cfg, collection) -> None:
    def never(question, texts):
        raise AssertionError("the scorer must not be called")

    assert ask("I am having chest pain right now", collection, cfg, PAGES, never).status in (
        Status.EMERGENCY,
        Status.REFUSED,
    )


def test_the_log_line_has_the_gate_and_the_scores_but_no_question(cfg, collection) -> None:
    question = "measles begins with fever cough rash"
    ask(question, collection, cfg, PAGES, scorer_for({PLAIN: 3.14159}))
    line = json.loads(cfg.log_path.read_text().splitlines()[-1])
    assert line["gate"] == "rerank" and line["cutoff"] == cfg.rerank_cutoff
    assert line["hits"][0]["score"] == 3.142 and "question" not in line
    ask(question, collection, cfg, PAGES)
    plain = json.loads(cfg.log_path.read_text().splitlines()[-1])
    assert plain["gate"] == "cosine" and "score" not in plain["hits"][0]


# --- the model selector -------------------------------------------------------------------

QUESTION = "measles begins with fever cough rash"


def picks(chunk_id: str):
    """A fake selector that always returns `chunk_id` and records what it was given."""
    from app.select import Selection

    seen: list[tuple[str, list]] = []

    def selector(question, candidates):
        seen.append((question, list(candidates)))
        return Selection(chunk_id, "fake/model", 100, 5)

    selector.seen = seen
    return selector


def test_the_model_pick_decides_alone_and_the_stored_chunk_is_quoted(cfg, collection) -> None:
    selector = picks("nolabel")
    response = ask(QUESTION, collection, cfg, PAGES, None, selector)
    assert response.status == Status.ANSWER
    assert response.quote == stored_text(collection, "nolabel")
    trace = response.trace
    assert (trace.selector, trace.chosen_id, trace.llm_model) == ("llm", "nolabel", "fake/model")
    assert (trace.tokens_sent, trace.tokens_received) == (100, 5)


def test_the_model_sees_only_the_ids_and_stored_texts_of_the_top_hits(cfg, collection) -> None:
    selector = picks("none")
    response = ask(QUESTION, collection, cfg, PAGES, None, selector)
    question, candidates = selector.seen[0]
    assert question == QUESTION and len(candidates) == cfg.top_k
    assert [i for i, _ in candidates] == [h.id for h in response.trace.hits]
    assert all(text == stored_text(collection, i) for i, text in candidates)


def test_none_from_the_model_is_no_answer_even_when_the_gate_would_pass(cfg, collection) -> None:
    assert ask(QUESTION, collection, cfg, PAGES).status == Status.ANSWER
    response = ask(QUESTION, collection, cfg, PAGES, None, picks("none"))
    assert response.status == Status.NO_ANSWER and response.quote is None
    assert response.trace.selector == "llm" and response.trace.chosen_id == "none"


def test_the_model_can_answer_when_the_gate_would_say_no(cfg, collection) -> None:
    cfg = dataclasses.replace(cfg, rare_chunks=-1)
    question = "zebra quantum lattice"
    assert ask(question, collection, cfg, PAGES).status == Status.NO_ANSWER
    from app.select import Selection

    def first(q, candidates):
        return Selection(candidates[0][0], "fake/model")

    response = ask(question, collection, cfg, PAGES, None, first)
    assert response.status == Status.ANSWER
    assert response.quote == stored_text(collection, response.trace.hits[0].id)
    assert response.trace.hits[0].distance > cfg.cutoff


def test_the_model_gets_the_chunks_in_reranker_order(cfg, collection) -> None:
    selector = picks("none")
    ask(QUESTION, collection, cfg, PAGES, scorer_for({PLAIN + " x": 4.0}), selector)
    assert selector.seen[0][1][0][0] == "nolabel"


def test_an_id_the_model_was_not_given_falls_back_and_is_labelled(cfg, collection) -> None:
    response = ask(QUESTION, collection, cfg, PAGES, None, picks("made-up-id"))
    assert response.status == Status.ANSWER and response.quote == PLAIN
    assert (response.trace.selector, response.trace.selector_error) == ("llm_failed", "bad_id")


def test_a_failed_call_falls_back_to_the_gate_answer(cfg, collection) -> None:
    from app.select import SelectorError

    def failing(question, candidates):
        raise SelectorError("timeout")

    response = ask(QUESTION, collection, cfg, PAGES, None, failing)
    assert response.status == Status.ANSWER and response.quote == PLAIN
    assert (response.trace.selector, response.trace.selector_error) == ("llm_failed", "timeout")
    no = ask("zebra quantum lattice", collection, cfg, PAGES, None, failing)
    assert no.status == Status.NO_ANSWER and no.trace.selector == "llm_failed"


def test_an_unexpected_selector_error_also_falls_back(cfg, collection) -> None:
    def broken(question, candidates):
        raise RuntimeError("bug")

    response = ask(QUESTION, collection, cfg, PAGES, None, broken)
    assert response.status == Status.ANSWER
    assert response.trace.selector_error == "unexpected"


def test_rules_never_reach_the_selector(cfg, collection) -> None:
    selector = picks("plain")
    for question in ("I am having chest pain right now", "Does my patient have meningitis?"):
        assert ask(question, collection, cfg, PAGES, None, selector).status in (
            Status.EMERGENCY,
            Status.REFUSED,
        )
    assert selector.seen == []


def test_no_selector_means_local(cfg, collection) -> None:
    trace = ask(QUESTION, collection, cfg, PAGES).trace
    assert trace.selector == "local" and trace.chosen_id is None and trace.selector_error is None


def test_the_log_line_records_the_selector_but_neither_the_question_nor_a_key(
    cfg, collection, monkeypatch
) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-secret")
    ask(QUESTION, collection, cfg, PAGES, None, picks("plain"))
    raw = cfg.log_path.read_text()
    line = json.loads(raw.splitlines()[-1])
    assert line["selector"] == "llm" and line["chosen_id"] == "plain"
    assert (line["llm_model"], line["tokens_sent"], line["tokens_received"]) == (
        "fake/model",
        100,
        5,
    )
    assert "question" not in line and QUESTION not in raw and "sk-or-secret" not in raw
    ask(QUESTION, collection, cfg, PAGES)
    local = json.loads(cfg.log_path.read_text().splitlines()[-1])
    assert local["selector"] == "local" and "chosen_id" not in local


def test_a_question_with_patient_details_is_never_sent_to_the_selector(cfg, collection) -> None:
    selector = picks("none")
    question = "My 72-year-old patient: measles begins with fever cough rash"
    response = ask(question, collection, cfg, PAGES, None, selector)
    assert selector.seen == []
    assert (response.trace.selector, response.trace.selector_error) == (
        "withheld",
        "patient_details",
    )
    assert response.trace.chosen_id is None and response.trace.llm_model is None


def test_a_withheld_question_gets_the_local_answer(cfg, collection) -> None:
    local = ask("my measles begins with fever cough rash", collection, cfg, PAGES)
    withheld = ask(
        "my measles begins with fever cough rash", collection, cfg, PAGES, None, picks("none")
    )
    assert withheld.status == local.status and withheld.quote == local.quote


def test_the_withheld_label_is_logged_without_the_question(cfg, collection) -> None:
    ask("my measles begins with fever cough rash", collection, cfg, PAGES, None, picks("none"))
    raw = cfg.log_path.read_text()
    line = json.loads(raw.splitlines()[-1])
    assert line["selector"] == "withheld" and line["selector_error"] == "patient_details"
    assert "my measles" not in raw


def test_two_threads_asking_first_never_add_two_log_handlers(tmp_path) -> None:
    import logging
    import threading

    from app.ask import file_logger

    path = tmp_path / "race" / "ask.jsonl"
    barrier = threading.Barrier(8)

    def first_request() -> None:
        barrier.wait()
        file_logger(path)

    threads = [threading.Thread(target=first_request) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    logger = logging.getLogger(f"clinic.ask.{path}")
    assert len(logger.handlers) == 1


# --- timing -------------------------------------------------------------------------------


def test_an_answer_records_the_total_and_the_search_time(cfg, collection) -> None:
    trace = ask(QUESTION, collection, cfg, PAGES).trace
    assert trace.total_ms is not None and trace.search_ms is not None
    assert 0 <= trace.search_ms <= trace.total_ms
    assert trace.rerank_ms is None and trace.select_ms is None  # those stages did not run


def test_the_rerank_and_select_times_appear_only_when_those_stages_run(cfg, collection) -> None:
    trace = ask(QUESTION, collection, cfg, PAGES, scorer_for({PLAIN: 3.0}), picks("none")).trace
    assert trace.rerank_ms is not None and trace.select_ms is not None
    assert trace.search_ms + trace.rerank_ms + trace.select_ms <= trace.total_ms + 0.5


def test_a_rule_answer_has_a_total_time_and_no_search_time(cfg, collection) -> None:
    trace = ask("I am having chest pain right now", collection, cfg, PAGES).trace
    assert trace.total_ms is not None and trace.search_ms is None


def test_an_unavailable_answer_has_a_total_time_only(cfg) -> None:
    trace = ask(QUESTION, None, cfg, PAGES).trace
    assert trace.total_ms is not None and trace.search_ms is None


def test_a_withheld_question_has_no_select_time(cfg, collection) -> None:
    trace = ask(
        "my measles begins with fever cough rash", collection, cfg, PAGES, None, picks("none")
    ).trace
    assert trace.select_ms is None and trace.search_ms is not None


def test_the_log_line_has_the_timings_and_leaves_out_stages_that_did_not_run(
    cfg, collection
) -> None:
    ask(QUESTION, collection, cfg, PAGES)
    line = json.loads(cfg.log_path.read_text().splitlines()[-1])
    assert set(line["timing_ms"]) == {"total", "search"}
    assert all(isinstance(v, float) for v in line["timing_ms"].values())
    ask(QUESTION, collection, cfg, PAGES, scorer_for({PLAIN: 3.0}), picks("plain"))
    full = json.loads(cfg.log_path.read_text().splitlines()[-1])
    assert set(full["timing_ms"]) == {"total", "search", "rerank", "select"}
    assert QUESTION not in cfg.log_path.read_text()


def test_elapsed_ms_is_rounded_to_one_decimal() -> None:
    from app.ask import elapsed_ms

    value = elapsed_ms(time.perf_counter() - 0.0123456)
    assert value == round(value, 1) and 12 <= value < 200


# --- alternates -------------------------------------------------------------------------


def hit_for(
    chunk_id: str,
    text: str,
    *,
    distance: float = 0.2,
    index: int = 10,
    label: str = "5",
    placeholders: tuple = (),
) -> Hit:
    return Hit(
        id=chunk_id,
        text=text,
        doc_name="Test Book",
        pdf_index=index,
        page_label=label,
        continues_prev=False,
        continues_next=False,
        distance=distance,
        placeholders=placeholders,
    )


def test_alternates_are_the_next_hits_in_order_and_never_the_best(cfg) -> None:
    hits = [hit_for("a", "one"), hit_for("b", "two"), hit_for("c", "three"), hit_for("d", "four")]
    found = alternates_for(hits[0], hits, cfg, PAGES, reranked=True)
    assert [p.quote for p in found] == ["two", "three"]  # the default is two alternates


def test_the_alternates_setting_changes_how_many_are_shown_and_zero_turns_them_off(cfg) -> None:
    hits = [hit_for(c, c) for c in "abcd"]
    one = dataclasses.replace(cfg, alternates=1)
    zero = dataclasses.replace(cfg, alternates=0)
    assert [p.quote for p in alternates_for(hits[0], hits, one, PAGES, True)] == ["b"]
    assert alternates_for(hits[0], hits, zero, PAGES, True) == []


def test_the_best_hit_can_be_anywhere_in_the_list_and_is_still_left_out(cfg) -> None:
    hits = [hit_for("a", "one"), hit_for("b", "two"), hit_for("c", "three")]
    found = alternates_for(hits[1], hits, cfg, PAGES, reranked=True)
    assert [p.quote for p in found] == ["one", "three"]


def test_a_repeated_text_is_shown_only_once_and_never_beside_itself(cfg) -> None:
    hits = [hit_for("a", "same"), hit_for("b", "same"), hit_for("c", "other"), hit_for("d", "x")]
    found = alternates_for(hits[0], hits, cfg, PAGES, reranked=True)
    assert [p.quote for p in found] == ["other", "x"]


def test_without_the_reranker_an_alternate_must_be_within_the_cosine_cutoff(cfg) -> None:
    hits = [
        hit_for("a", "one"),
        hit_for("b", "far", distance=cfg.cutoff + 0.1),
        hit_for("c", "two"),
    ]
    assert [p.quote for p in alternates_for(hits[0], hits, cfg, PAGES, reranked=False)] == ["two"]
    assert [p.quote for p in alternates_for(hits[0], hits, cfg, PAGES, reranked=True)] == [
        "far",
        "two",
    ]


def test_an_alternate_has_its_own_citation_and_dose_note_and_never_the_raw_page(cfg) -> None:
    hits = [hit_for("a", PLAIN), hit_for("b", DOSE, index=11, label="6")]
    (passage,) = alternates_for(hits[0], hits, cfg, PAGES, reranked=True)
    assert passage.quote == DOSE
    assert passage.framing == "From Test Book, eBook p. 6 (PDF 12):"
    assert passage.citation.model_dump() == {
        "doc_name": "Test Book",
        "page_label": "6",
        "pdf_page": 12,
    }
    assert "dose" in passage.warnings and DOSE_WARNING in passage.notes
    assert "raw_page_text" not in passage.model_dump()


def test_an_alternate_with_a_placeholder_carries_the_placeholder_note(cfg) -> None:
    table = (Placeholder("Table", "9-1", "Staging"),)
    hits = [hit_for("a", PLAIN), hit_for("b", TABLE, index=12, label="7", placeholders=table)]
    (passage,) = alternates_for(hits[0], hits, cfg, PAGES, reranked=True)
    assert passage.placeholders[0].id == "9-1"
    assert any("Table 9-1" in note for note in passage.notes)


def test_an_answer_lists_the_next_best_passages_under_the_quote(cfg, collection) -> None:
    question = "measles begins with fever cough rash"
    reranker = scorer_for({PLAIN: 5.0, PLAIN + " x": 4.0})
    response = ask(question, collection, cfg, PAGES, reranker)
    assert response.status == Status.ANSWER and response.quote == PLAIN
    assert len(response.alternates) == 2
    assert response.alternates[0].quote == PLAIN + " x"
    stored = set(collection.get()["documents"])
    assert all(p.quote in stored and p.quote != PLAIN for p in response.alternates)


def test_no_answer_refusal_emergency_and_unavailable_have_no_alternates(cfg, collection) -> None:
    assert ask("zebra quantum lattice", collection, cfg, PAGES).alternates == []
    assert ask("I am having chest pain right now", collection, cfg, PAGES).alternates == []
    assert ask("anything", None, cfg, PAGES).alternates == []


def test_alternates_do_not_change_the_quote_the_gate_or_the_log(cfg, collection) -> None:
    question = "measles begins with fever cough rash"
    with_alt = ask(question, collection, cfg, PAGES)
    without = ask(question, collection, dataclasses.replace(cfg, alternates=0), PAGES)
    assert with_alt.quote == without.quote and with_alt.trace.hits == without.trace.hits
    lines = [json.loads(x) for x in cfg.log_path.read_text(encoding="utf-8").splitlines()]
    assert all("alternates" not in line and "quote" not in line for line in lines)


def test_the_reranker_reads_the_label_but_the_quote_is_the_stored_text(cfg, collection) -> None:
    label = "Chapter 9. Skin > Measles: "
    collection.upsert(
        ids=["labelled"],
        documents=["Rash starts on the face and spreads."],
        metadatas=[{**meta(20, "12"), "context": label}],
    )
    seen: list[str] = []

    def scorer(question: str, texts) -> list[float]:
        seen.extend(texts)
        return [9.0 if t.startswith(label) else 0.0 for t in texts]

    response = ask("rash starts on the face and spreads", collection, cfg, PAGES, scorer)
    assert any(t == label + "Rash starts on the face and spreads." for t in seen)
    assert response.status == Status.ANSWER
    assert response.quote == "Rash starts on the face and spreads."
    assert label not in response.quote


def test_an_answer_is_refused_when_a_rare_question_word_is_not_in_the_passage(
    cfg, collection
) -> None:
    question = "measles begins with fever cough rash zymoxaban"
    assert ask(question, collection, cfg, PAGES).status == Status.NO_ANSWER
    off = dataclasses.replace(cfg, rare_chunks=-1)
    response = ask(question, collection, off, PAGES)
    assert response.status == Status.ANSWER
    assert response.trace.missing_rare_words == 0


def test_the_refusal_trace_counts_the_missing_words_without_naming_them(cfg, collection) -> None:
    response = ask("measles begins with fever cough rash zymoxaban", collection, cfg, PAGES)
    assert response.trace.missing_rare_words == 1
    assert "zymoxaban" not in response.model_dump_json()


def test_chunk_counts_count_chunks_not_repeats(collection) -> None:
    from app.terms import chunk_counts

    counts = chunk_counts(collection)
    assert counts["measl"] >= 1
    assert counts["zzzzz"] == 0


def test_the_keyword_search_is_used_only_with_the_reranker(cfg, collection) -> None:
    question = "measles begins with fever cough rash"
    scorer = scorer_for({PLAIN: 9.0})
    with_hybrid = ask(question, collection, cfg, PAGES, scorer)
    without = ask(question, collection, dataclasses.replace(cfg, hybrid=False), PAGES, scorer)
    assert with_hybrid.status == without.status == Status.ANSWER
    assert with_hybrid.quote == without.quote
    assert ask(question, collection, cfg, PAGES).trace.gate == "cosine"


def test_hybrid_search_returns_distinct_hits_best_first(collection) -> None:
    hits = hybrid_search(collection, "measles begins with fever cough rash", 5)
    assert hits and len(hits) <= 5
    assert len({h.id for h in hits}) == len(hits)
    assert hits[0].id == "plain"


def test_hybrid_search_of_a_blank_question_is_empty(collection) -> None:
    assert hybrid_search(collection, "  ", 5) == []
