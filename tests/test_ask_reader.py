import dataclasses
import json
from pathlib import Path

import chromadb
import pytest
from chromadb.config import Settings as ChromaSettings

from app.ask import WARNING_DOSE, Status, ask
from app.config import Settings, collection_name
from app.policy import NO_ANSWER
from app.reader import Passage, ReaderError, Reading

PDF_HASH = "ab" * 32
MEASLES = "Measles begins with fever cough and a red rash on the face."
DOSE = "Give amoxicillin 500 mg orally every 8 hours for ten days."
GOUT = "Gout causes a painful swollen big toe joint."
PAGES = {10: "raw page text"}


def meta(index: int, label: str) -> dict:
    return {
        "doc_name": "Test Book", "pdf_index": index, "page_label": label, "chunk_no": 0,
        "continues_prev": False, "continues_next": False, "placeholders": json.dumps([]),
    }  # fmt: skip


@pytest.fixture
def cfg(settings: Settings, tmp_path: Path) -> Settings:
    return dataclasses.replace(
        settings, log_path=tmp_path / "logs" / "ask.jsonl", reader="openrouter"
    )


@pytest.fixture
def collection(cfg: Settings, tmp_path: Path, fake_embedder) -> chromadb.Collection:
    client = chromadb.PersistentClient(
        path=str(tmp_path / "chroma"), settings=ChromaSettings(anonymized_telemetry=False)
    )
    made = client.create_collection(
        collection_name(cfg, PDF_HASH),
        embedding_function=fake_embedder,
        configuration={"hnsw": {"space": "cosine"}},
    )
    made.upsert(
        ids=["measles", "dose", "gout"],
        documents=[MEASLES, DOSE, GOUT],
        metadatas=[meta(10, "5"), meta(11, "6"), meta(12, "7")],
    )
    return made


def scorer(question: str, texts) -> list[float]:
    words = set(question.lower().split())
    return [float(len(words & set(text.lower().split()))) for text in texts]


class FakeReader:
    """Stands in for OpenRouterReader: records what it was given and replies as told."""

    def __init__(self, queries=None, reading=None, plan_error=None, read_error=None) -> None:
        self.queries, self.reading = queries, reading
        self.plan_error, self.read_error = plan_error, read_error
        self.planned: list[str] = []
        self.read_calls: list[tuple[str, list[Passage]]] = []

    def plan(self, question: str) -> list[str]:
        self.planned.append(question)
        if self.plan_error:
            raise self.plan_error
        return self.queries or [question]

    def read(self, question: str, passages) -> Reading:
        self.read_calls.append((question, list(passages)))
        if self.read_error:
            raise self.read_error
        return self.reading(passages) if callable(self.reading) else self.reading


def reading(answer="Measles starts with fever, cough and a rash.", sources=("c1",), gaps=""):
    return Reading(answer, tuple(sources) if answer else (), gaps, "gemini-test", 100, 20)


def run(question, cfg, collection, reader, **extra):
    return ask(question, collection, cfg, PAGES, scorer, None, None, reader, **extra)


# --- an answer ---------------------------------------------------------------------------------


def test_the_reader_writes_the_answer_and_the_stored_passage_is_its_source(cfg, collection) -> None:
    fake = FakeReader(reading=lambda ps: reading(sources=[ps[0].id]))
    response = run("measles fever cough rash", cfg, collection, fake)
    assert response.status == Status.ANSWER
    assert response.answer == "Measles starts with fever, cough and a rash."
    assert response.quote == MEASLES  # the source is shown exactly as stored
    assert response.citation.pdf_page == 11
    assert response.framing == "From Test Book, eBook p. 5 (PDF 11):"
    assert response.trace.reader == "openrouter"
    assert response.trace.reader_cited == 1
    assert response.trace.llm_model == "gemini-test"


def test_the_reader_sees_numbered_passages_with_their_page_and_topic(cfg, collection) -> None:
    fake = FakeReader(reading=lambda ps: reading(sources=[ps[0].id]))
    run("measles fever cough rash", cfg, collection, fake)
    question, passages = fake.read_calls[0]
    assert question == "measles fever cough rash"
    assert [p.id for p in passages] == ["c1", "c2", "c3"]
    assert passages[0].where == "eBook p. 5 (PDF 11)" and passages[0].text == MEASLES


def test_further_sources_follow_as_alternates_each_with_its_own_citation(cfg, collection) -> None:
    fake = FakeReader(reading=lambda ps: reading(sources=[ps[0].id, ps[1].id]))
    response = run("measles fever cough rash", cfg, collection, fake)
    assert len(response.alternates) == 1
    assert response.alternates[0].quote != response.quote
    assert response.alternates[0].citation.page_label in {"6", "7"}


def test_the_planner_queries_are_searched_and_counted(cfg, collection) -> None:
    fake = FakeReader(
        queries=["measles fever cough rash", "gout toe joint"],
        reading=lambda ps: reading(sources=[ps[0].id]),
    )
    response = run("measles fever and gout toe", cfg, collection, fake)
    assert fake.planned == ["measles fever and gout toe"]
    assert response.trace.reader_queries == 2
    assert response.trace.reader_pool == 3


def test_a_dose_in_the_answer_gets_the_dose_warning(cfg, collection) -> None:
    fake = FakeReader(
        reading=lambda ps: reading("Give amoxicillin 500 mg orally every 8 hours.", [ps[0].id])
    )
    response = run("amoxicillin 500 mg orally every 8 hours ten days", cfg, collection, fake)
    assert response.status == Status.ANSWER
    assert WARNING_DOSE in response.warnings and response.notes


def test_the_answers_gaps_are_passed_on(cfg, collection) -> None:
    fake = FakeReader(reading=lambda ps: reading(sources=[ps[0].id], gaps="the vaccine schedule"))
    assert run("measles fever", cfg, collection, fake).answer_gaps == "the vaccine schedule"


# --- "I don't know" ----------------------------------------------------------------------------


def test_a_null_answer_is_i_dont_know_with_no_quote(cfg, collection) -> None:
    fake = FakeReader(reading=Reading(None, (), "everything", "gemini-test"))
    response = run("measles fever", cfg, collection, fake)
    assert response.status == Status.NO_ANSWER
    assert response.message == NO_ANSWER
    assert response.quote is None and response.answer is None
    assert response.trace.reader == "no_answer"


# --- the fallbacks -----------------------------------------------------------------------------


def test_a_reader_failure_falls_back_to_the_stored_quote(cfg, collection) -> None:
    fake = FakeReader(read_error=ReaderError("rate_limit"))
    response = run("measles begins with fever cough rash", cfg, collection, fake)
    assert response.status == Status.ANSWER
    assert response.quote == MEASLES and response.answer is None
    assert (response.trace.reader, response.trace.reader_error) == ("failed", "rate_limit")
    assert response.trace.gate == "rerank"  # the local gate answered


def test_an_unexpected_reader_bug_also_falls_back(cfg, collection) -> None:
    fake = FakeReader(read_error=ValueError("bug"))
    response = run("measles begins with fever cough rash", cfg, collection, fake)
    assert response.quote == MEASLES
    assert response.trace.reader_error == "unexpected"


def test_a_planner_failure_means_a_plain_search_and_the_reader_still_answers(
    cfg, collection
) -> None:
    fake = FakeReader(
        plan_error=ReaderError("timeout"), reading=lambda ps: reading(sources=[ps[0].id])
    )
    response = run("measles fever cough rash", cfg, collection, fake)
    assert response.answer and response.trace.reader == "openrouter"
    assert response.trace.reader_error == "plan_timeout"
    assert response.trace.reader_queries == 1


def test_an_answer_with_a_number_the_sources_lack_is_not_shown(cfg, collection) -> None:
    fake = FakeReader(
        reading=lambda ps: reading("Give amoxicillin 900 mg every 8 hours.", [ps[0].id])
    )
    response = run("amoxicillin orally every 8 hours ten days", cfg, collection, fake)
    assert response.answer is None  # the model's 900 is not in the book text
    assert (response.trace.reader, response.trace.reader_error) == (
        "unverified", "number_not_in_sources",
    )  # fmt: skip
    assert response.status == Status.ANSWER and response.quote == DOSE  # the stored quote instead


def test_a_search_failure_falls_back_to_the_local_answer(cfg, collection, monkeypatch) -> None:
    def broken(*args, **kwargs):
        raise RuntimeError("index problem")

    monkeypatch.setattr("app.ask.build_pool", broken)
    response = run("measles begins with fever cough rash", cfg, collection, FakeReader())
    assert response.quote == MEASLES
    assert (response.trace.reader, response.trace.reader_error) == ("failed", "search")


# --- what must never reach the model -----------------------------------------------------------


def test_a_question_with_a_persons_details_is_not_sent(cfg, collection) -> None:
    fake = FakeReader(reading=reading())
    response = run("My patient John Smith DOB 04/12/1980 has measles fever", cfg, collection, fake)
    assert fake.planned == [] and fake.read_calls == []
    assert response.trace.reader == "withheld"
    assert response.trace.reader_error == "patient_details"


@pytest.mark.parametrize(
    ("question", "status"),
    [
        ("He is not breathing and has chest pain", Status.EMERGENCY),
        ("What dose of amoxicillin should I give my patient", Status.REFUSED),
    ],
)
def test_emergency_and_refusal_rules_run_before_the_reader(
    cfg, collection, question, status
) -> None:
    fake = FakeReader(reading=reading())
    response = run(question, cfg, collection, fake)
    assert response.status == status
    assert fake.planned == [] and fake.read_calls == []


def test_without_an_index_the_reader_is_not_called(cfg) -> None:
    fake = FakeReader(reading=reading())
    response = ask("measles", None, cfg, PAGES, scorer, None, None, fake)
    assert response.status == Status.UNAVAILABLE and fake.planned == []


def test_no_reranker_means_no_reader(cfg, collection) -> None:
    fake = FakeReader(reading=reading())
    response = ask("measles fever cough rash", collection, cfg, PAGES, None, None, None, fake)
    assert fake.planned == [] and response.answer is None


def test_hybrid_off_means_no_reader(cfg, collection) -> None:
    fake = FakeReader(reading=reading())
    off = dataclasses.replace(cfg, hybrid=False)
    run("measles fever cough rash", off, collection, fake)
    assert fake.planned == []


# --- the log -----------------------------------------------------------------------------------


def test_the_log_line_has_reader_counts_and_never_the_question_or_the_answer(
    cfg, collection
) -> None:
    fake = FakeReader(reading=lambda ps: reading(sources=[ps[0].id]))
    run("measles fever cough rash", cfg, collection, fake)
    line = cfg.log_path.read_text().strip().splitlines()[-1]
    record = json.loads(line)
    assert record["reader"] == "openrouter"
    assert record["reader_counts"] == {"queries": 1, "pool": 3, "cited": 1}
    assert "plan" in record["timing_ms"] and "read" in record["timing_ms"]
    assert "measles fever" not in line and "Measles starts" not in line


def test_a_response_without_the_reader_has_no_reader_fields_in_the_log(cfg, collection) -> None:
    ask("measles begins with fever cough rash", collection, cfg, PAGES, scorer)
    record = json.loads(cfg.log_path.read_text().strip().splitlines()[-1])
    assert "reader" not in record


# --- a rare word of the question must be in what the answer cites ------------------------------

LINEZOLID = "Linezolid is given for resistant infections of the skin and lung."


def add_linezolid(collection: chromadb.Collection) -> None:
    collection.upsert(ids=["linezolid"], documents=[LINEZOLID], metadatas=[meta(13, "8")])


def cites(passage_text: str):
    """A reading that cites the first passage whose text starts with `passage_text`."""

    def make(passages):
        chosen = next(p for p in passages if p.text.startswith(passage_text))
        return reading("It is given for resistant infections.", [chosen.id])

    return make


def test_a_question_word_the_book_never_prints_drops_the_written_answer(cfg, collection) -> None:
    # "Eylea" is in no chunk, and the planner's generic name is not in the cited passage either.
    fake = FakeReader(
        queries=["aflibercept (Eylea) for measles rash"],
        reading=lambda ps: reading(sources=[ps[0].id]),
    )
    response = run("Does Eylea treat measles rash?", cfg, collection, fake)
    assert response.answer is None
    assert response.status == Status.NO_ANSWER
    assert response.trace.reader == "unverified"
    assert response.trace.reader_error == "term_not_in_sources"
    assert response.trace.missing_rare_words >= 1


def test_a_brand_name_is_covered_when_its_generic_name_is_in_the_cited_passage(
    cfg, collection
) -> None:
    add_linezolid(collection)
    fake = FakeReader(
        queries=["linezolid (Zyvox) for resistant infections"], reading=cites("Linezolid")
    )
    response = run("Is Zyvox given for resistant infections?", cfg, collection, fake)
    assert response.status == Status.ANSWER
    assert response.answer == "It is given for resistant infections."
    assert response.trace.reader == "openrouter" and response.trace.reader_error is None


def test_a_brand_name_is_not_covered_when_the_generic_is_not_in_the_cited_passage(
    cfg, collection
) -> None:
    add_linezolid(collection)
    # The planner named linezolid, but the answer cites the measles passage, not the linezolid one.
    fake = FakeReader(
        queries=["linezolid (Zyvox) for resistant infections"], reading=cites("Measles")
    )
    response = run("Is Zyvox given for resistant infections?", cfg, collection, fake)
    assert response.answer is None
    assert response.trace.reader_error == "term_not_in_sources"


def test_a_brand_name_with_no_planner_help_is_not_covered(cfg, collection) -> None:
    add_linezolid(collection)
    fake = FakeReader(reading=cites("Linezolid"))  # the plain question only, no generic name
    response = run("Is Zyvox given for resistant infections?", cfg, collection, fake)
    assert response.answer is None
    assert response.trace.reader_error == "term_not_in_sources"


def test_the_rare_word_rule_can_be_switched_off_with_the_same_setting_as_the_local_one(
    cfg, collection
) -> None:
    off = dataclasses.replace(cfg, rare_chunks=-1)
    fake = FakeReader(reading=lambda ps: reading(sources=[ps[0].id]))
    response = run("Does Eylea treat measles rash?", off, collection, fake)
    assert response.status == Status.ANSWER and response.answer


def test_the_dropped_answer_text_is_never_logged(cfg, collection) -> None:
    fake = FakeReader(reading=lambda ps: reading(sources=[ps[0].id]))
    run("Does Eylea treat measles rash?", cfg, collection, fake)
    record = json.loads(cfg.log_path.read_text().splitlines()[-1])
    assert record["reader_error"] == "term_not_in_sources"
    assert "Eylea" not in json.dumps(record) and "fever" not in json.dumps(record)


def test_two_ordinary_missing_words_do_not_drop_a_written_answer(cfg, collection) -> None:
    # "fever" and "rash" are common enough in the book; only a nearly absent word drops an answer.
    fake = FakeReader(reading=lambda ps: reading(sources=[ps[2].id]))
    response = run("measles fever cough rash", cfg, collection, fake)
    assert response.status == Status.ANSWER


# --- the note that explains a brand name -------------------------------------------------------


def test_a_brand_name_gets_a_note_saying_what_the_book_calls_it(cfg, collection) -> None:
    add_linezolid(collection)
    fake = FakeReader(
        queries=["linezolid (Zyvox) for resistant infections"], reading=cites("Linezolid")
    )
    response = run("Is Zyvox given for resistant infections?", cfg, collection, fake)
    assert response.status == Status.ANSWER
    assert response.name_notes == ["You asked about Zyvox; the book calls it linezolid."]


def test_a_question_with_no_brand_name_gets_no_name_note(cfg, collection) -> None:
    fake = FakeReader(reading=lambda ps: reading(sources=[ps[0].id]))
    response = run("measles fever cough rash", cfg, collection, fake)
    assert response.status == Status.ANSWER and response.name_notes == []


def test_the_local_answer_has_no_name_notes(cfg, collection) -> None:
    response = run("measles fever cough rash", cfg, collection, None)
    assert response.name_notes == []
