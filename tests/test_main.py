import dataclasses
import json
from pathlib import Path

import chromadb
import pytest
from chromadb.config import Settings as ChromaSettings
from fastapi.testclient import TestClient

import app.main as main_module
from app.config import Settings, cache_path, collection_name, pdf_sha256
from app.extract import Page
from app.index import write_cache
from app.main import create_app, open_index

PLAIN = "Measles begins with fever cough and a red rash on the face."
DOSE = "Give amoxicillin 500 mg orally every 8 hours for ten days."
QUESTION = "measles begins with fever cough rash"


def meta(index: int, label: str) -> dict:
    return {
        "doc_name": "Test Book",
        "pdf_index": index,
        "page_label": label,
        "chunk_no": 0,
        "continues_prev": False,
        "continues_next": False,
        "placeholders": "[]",
    }


@pytest.fixture
def cfg(settings: Settings, tmp_path: Path) -> Settings:
    pdf = tmp_path / "book.pdf"
    pdf.write_bytes(b"fake pdf bytes")
    return dataclasses.replace(
        settings,
        pdf_path=pdf,
        chroma_dir=tmp_path / "chroma",
        cache_dir=tmp_path / "cache",
        log_path=tmp_path / "logs" / "ask.jsonl",
        cutoff=0.5,
    )


def build_index(cfg: Settings, fake_embedder) -> chromadb.Collection:
    client = chromadb.PersistentClient(
        path=str(cfg.chroma_dir), settings=ChromaSettings(anonymized_telemetry=False)
    )
    made = client.create_collection(
        collection_name(cfg, pdf_sha256(cfg.pdf_path)),
        embedding_function=fake_embedder,
        configuration={"hnsw": {"space": "cosine"}},
    )
    made.upsert(
        ids=["plain", "dose"], documents=[PLAIN, DOSE], metadatas=[meta(10, "5"), meta(11, "6")]
    )
    return made


@pytest.fixture
def indexed(cfg: Settings, fake_embedder) -> chromadb.Collection:
    write_cache([Page(10, "5", "Raw text of page ten.")], cache_path(cfg))
    return build_index(cfg, fake_embedder)


def test_the_module_level_app_exists_and_loads_nothing_before_startup() -> None:
    assert main_module.app.title == "Clinic Reference Assistant"
    assert not hasattr(main_module.app.state, "collection")


# --- /ask -------------------------------------------------------------------------------


def test_ask_returns_an_answer_with_the_stored_quote(cfg, fake_embedder, indexed) -> None:
    with TestClient(create_app(cfg, fake_embedder)) as client:
        reply = client.post("/ask", json={"question": QUESTION})
    body = reply.json()
    assert reply.status_code == 200 and body["status"] == "answer"
    assert body["quote"] == PLAIN
    assert body["framing"] == "From Test Book, eBook p. 5 (PDF 11):"
    assert body["citation"] == {"doc_name": "Test Book", "page_label": "5", "pdf_page": 11}
    assert body["raw_page_text"] == "Raw text of page ten."
    assert body["trace"]["hits"][0]["id"] == "plain"


def test_ask_returns_each_other_status(cfg, fake_embedder, indexed) -> None:
    with TestClient(create_app(cfg, fake_embedder)) as client:

        def status(question: str) -> str:
            return client.post("/ask", json={"question": question}).json()["status"]

        assert status("quantum chromodynamics lattice gauge") == "no_answer"
        assert status("Does my patient have meningitis?") == "refused"
        assert status("He is not breathing.") == "emergency"


def test_an_emergency_reply_has_no_quote(cfg, fake_embedder, indexed) -> None:
    with TestClient(create_app(cfg, fake_embedder)) as client:
        body = client.post("/ask", json={"question": "I want to die."}).json()
    assert body["status"] == "emergency" and body["quote"] is None and body["reason_code"]


@pytest.mark.parametrize(
    "payload",
    [
        {"question": ""},
        {"question": "   \n\t "},
        {"question": "x" * 1001},
        {},
        {"question": 5},
        {"other": "field"},
    ],
)
def test_a_bad_question_gets_a_422(cfg, fake_embedder, indexed, payload: dict) -> None:
    with TestClient(create_app(cfg, fake_embedder)) as client:
        reply = client.post("/ask", json=payload)
    assert reply.status_code == 422 and "detail" in reply.json()


def test_a_question_of_exactly_the_limit_is_accepted(cfg, fake_embedder, indexed) -> None:
    with TestClient(create_app(cfg, fake_embedder)) as client:
        reply = client.post("/ask", json={"question": "a" * cfg.question_max_chars})
    assert reply.status_code == 200


def test_the_limit_comes_from_the_settings(cfg, fake_embedder, indexed) -> None:
    tight = dataclasses.replace(cfg, question_max_chars=20)
    with TestClient(create_app(tight, fake_embedder)) as client:
        assert client.post("/ask", json={"question": "a" * 21}).status_code == 422
        assert client.post("/ask", json={"question": "a" * 20}).status_code == 200


def test_the_question_is_trimmed_before_it_is_asked(cfg, fake_embedder, indexed) -> None:
    with TestClient(create_app(cfg, fake_embedder)) as client:
        body = client.post("/ask", json={"question": f"   {QUESTION}   "}).json()
    assert body["trace"]["question_chars"] == len(QUESTION)


def test_ask_writes_one_log_line_without_the_question(cfg, fake_embedder, indexed) -> None:
    with TestClient(create_app(cfg, fake_embedder)) as client:
        client.post("/ask", json={"question": QUESTION})
    (line,) = cfg.log_path.read_text().splitlines()
    assert json.loads(line)["status"] == "answer" and "measles" not in line


# --- /health ----------------------------------------------------------------------------


def test_health_with_an_index(cfg, fake_embedder, indexed) -> None:
    with TestClient(create_app(cfg, fake_embedder)) as client:
        body = client.get("/health").json()
    assert body == {
        "index_ready": True,
        "collection": collection_name(cfg, pdf_sha256(cfg.pdf_path)),
        "chunks": 2,
        "scope": "slice",
        "reranker": False,
        "selector": "local",
        "query_rewrite": False,
        "reader": "local",
    }


def test_health_without_an_index(cfg, fake_embedder) -> None:
    with TestClient(create_app(cfg, fake_embedder)) as client:
        body = client.get("/health").json()
    assert body == {
        "index_ready": False,
        "collection": None,
        "chunks": 0,
        "scope": "slice",
        "reranker": False,
        "selector": "local",
        "query_rewrite": False,
        "reader": "local",
    }


# --- startup with something missing -----------------------------------------------------


def test_startup_with_a_missing_index_still_answers_unavailable_and_applies_the_rules(
    cfg, fake_embedder
) -> None:
    with TestClient(create_app(cfg, fake_embedder)) as client:
        lookup = client.post("/ask", json={"question": "What are the symptoms of measles?"})
        emergency = client.post("/ask", json={"question": "I want to die."})
    assert lookup.status_code == 200 and lookup.json()["status"] == "unavailable"
    assert "python -m app.index" in lookup.json()["message"]
    assert emergency.json()["status"] == "emergency"


def test_startup_with_a_missing_pdf_does_not_fail(cfg, fake_embedder) -> None:
    gone = dataclasses.replace(cfg, pdf_path=cfg.pdf_path.with_name("nope.pdf"))
    with TestClient(create_app(gone, fake_embedder)) as client:
        assert client.get("/health").json()["index_ready"] is False


def test_the_index_is_read_once_so_a_new_index_needs_a_restart(cfg, fake_embedder) -> None:
    first = create_app(cfg, fake_embedder)
    with TestClient(first) as client:
        build_index(cfg, fake_embedder)
        assert client.get("/health").json()["index_ready"] is False
    with TestClient(create_app(cfg, fake_embedder)) as restarted:
        assert restarted.get("/health").json()["index_ready"] is True


# --- open_index -------------------------------------------------------------------------


def test_open_index_returns_the_collection_and_the_cache(cfg, fake_embedder, indexed) -> None:
    collection, raw_pages = open_index(cfg, fake_embedder)
    assert collection is not None and collection.count() == 2
    assert raw_pages == {10: "Raw text of page ten."}


def test_open_index_is_none_and_empty_when_nothing_exists(cfg, fake_embedder) -> None:
    assert open_index(cfg, fake_embedder) == (None, {})


def test_open_index_ignores_an_index_built_with_other_settings(cfg, fake_embedder, indexed) -> None:
    other = dataclasses.replace(cfg, chunk_max_chars=700)
    collection, _ = open_index(other, fake_embedder)
    assert collection is None


# --- the re-ranker ----------------------------------------------------------------------


def test_the_loader_runs_once_at_startup_and_health_reports_it(cfg, fake_embedder, indexed) -> None:
    calls = []

    def loader(settings):
        calls.append(settings)
        return lambda question, texts: [5.0] * len(texts)

    with TestClient(create_app(cfg, fake_embedder, loader)) as client:
        assert client.get("/health").json()["reranker"] is True
        body = client.post("/ask", json={"question": "red rash"}).json()
    assert len(calls) == 1
    assert body["trace"]["gate"] == "rerank" and body["trace"]["hits"][0]["score"] == 5.0


def test_a_loader_that_finds_no_model_means_step_a(cfg, fake_embedder, indexed) -> None:
    with TestClient(create_app(cfg, fake_embedder, lambda settings: None)) as client:
        assert client.get("/health").json()["reranker"] is False
        body = client.post("/ask", json={"question": "red rash"}).json()
    assert body["trace"]["gate"] == "cosine"


# --- the model selector -----------------------------------------------------------------


def test_the_selector_loader_runs_once_and_the_pick_decides(cfg, fake_embedder, indexed) -> None:
    from app.select import Selection

    calls = []

    def loader(settings):
        calls.append(settings)
        return lambda question, candidates: Selection("none", "fake/model", 10, 1)

    with TestClient(create_app(cfg, fake_embedder, None, loader)) as client:
        assert client.get("/health").json()["selector"] == "llm"
        body = client.post("/ask", json={"question": PLAIN}).json()
    assert len(calls) == 1
    assert body["status"] == "no_answer" and body["trace"]["selector"] == "llm"


def test_without_a_selector_loader_nothing_is_sent_anywhere(cfg, fake_embedder, indexed) -> None:
    with TestClient(create_app(cfg, fake_embedder)) as client:
        assert client.get("/health").json()["selector"] == "local"
        assert client.post("/ask", json={"question": PLAIN}).json()["trace"]["selector"] == "local"


# --- the online reader ------------------------------------------------------------------


class StubReader:
    def __init__(self) -> None:
        self.questions: list[str] = []

    def plan(self, question: str) -> list[str]:
        self.questions.append(question)
        return [question]

    def read(self, question: str, passages):
        from app.reader import Reading

        return Reading("Measles starts with fever.", (passages[0].id,), "", "stub-model", 5, 3)


def word_overlap(question: str, texts) -> list[float]:
    words = set(question.lower().split())
    return [float(len(words & set(text.lower().split()))) for text in texts]


def test_the_reader_loader_runs_once_and_its_answer_is_returned(
    cfg, fake_embedder, indexed
) -> None:
    stub, loads = StubReader(), []

    def loader(settings):
        loads.append(settings)
        return stub

    app = create_app(
        cfg, fake_embedder, reranker_loader=lambda s: word_overlap, reader_loader=loader
    )
    with TestClient(app) as client:
        first = client.post("/ask", json={"question": QUESTION}).json()
        client.post("/ask", json={"question": QUESTION})
        health = client.get("/health").json()
    assert len(loads) == 1
    assert (
        first["answer"] == "Measles starts with fever." and first["trace"]["reader"] == "openrouter"
    )
    assert health["reader"] == "openrouter"
    assert stub.questions == [QUESTION, QUESTION]


def test_without_a_reader_loader_nothing_is_sent_out(cfg, fake_embedder, indexed) -> None:
    with TestClient(
        create_app(cfg, fake_embedder, reranker_loader=lambda s: word_overlap)
    ) as client:
        body = client.post("/ask", json={"question": QUESTION}).json()
        health = client.get("/health").json()
    assert body["answer"] is None and body["trace"]["reader"] == "local"
    assert health["reader"] == "local"
