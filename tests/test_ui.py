import html
from pathlib import Path

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from app import policy
from app.config import Settings
from ui import streamlit_app as ui

SCRIPT = str(Path(__file__).resolve().parent.parent / "ui" / "streamlit_app.py")

TRACE = {
    "rule_name": None,
    "reason_code": None,
    "hits": [
        {"id": "c1", "distance": 0.31234, "page_label": "5", "pdf_page": 15},
        {"id": "c2", "distance": 0.6, "page_label": "", "pdf_page": 40},
    ],
    "cutoff": 0.5,
    "question_chars": 22,
}


def answer(**changes) -> dict:
    base = {
        "status": "answer",
        "framing": "From Test Book, eBook p. 5 (PDF 15):",
        "quote": "Give 5 mg * daily & rest.",
        "message": None,
        "citation": {"doc_name": "Test Book", "page_label": "5", "pdf_page": 15},
        "warnings": ["dose"],
        "notes": ["Quoted from the book. Verify against current labeling."],
        "continuation": None,
        "raw_page_text": "The raw page text.",
        "trace": TRACE,
    }
    base.update(changes)
    return base


def other(status: str, message: str = "A fixed message.", **changes) -> dict:
    base = {"status": status, "message": message, "trace": {**TRACE, "hits": []}, "notes": []}
    base.update(changes)
    return base


class FakeReply:
    def __init__(self, status_code: int = 200, body: dict | None = None) -> None:
        self.status_code = status_code
        self._body = body or {}

    def json(self) -> dict:
        return self._body

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise httpx.HTTPStatusError("bad", request=None, response=None)  # type: ignore[arg-type]


# --- constants and helpers --------------------------------------------------------------


def test_the_footer_text_and_the_limit_match_the_app(settings: Settings) -> None:
    assert ui.NOT_MEDICAL_ADVICE == policy.NOT_MEDICAL_ADVICE
    assert ui.QUESTION_MAX_CHARS == settings.question_max_chars


def test_the_ui_does_not_import_the_app_package() -> None:
    source = Path(SCRIPT).read_text()
    assert "from app" not in source and "import app" not in source


@pytest.mark.parametrize(
    ("status", "kind"),
    [
        ("answer", "success"),
        ("no_answer", "info"),
        ("refused", "warning"),
        ("emergency", "error"),
        ("unavailable", "error"),
        ("something_new", "error"),
    ],
)
def test_box_kind_for_each_status(status: str, kind: str) -> None:
    assert ui.box_kind(status) == kind


def test_no_answer_refusal_and_emergency_use_different_boxes() -> None:
    kinds = {ui.box_kind(s) for s in ("no_answer", "refused", "emergency")}
    assert len(kinds) == 3


def test_where_line_with_and_without_a_label() -> None:
    assert ui.where_line({"page_label": "12", "pdf_page": 22}) == "eBook p. 12 (PDF 22)"
    assert ui.where_line({"page_label": "", "pdf_page": 22}) == "PDF 22"
    assert ui.where_line({"pdf_page": 22}) == "PDF 22"


def test_continuation_label_names_the_direction() -> None:
    assert "next page" in ui.continuation_label(["dose", "continues_next"])
    assert "previous page" in ui.continuation_label(["dose", "continues_prev"])
    for label in (ui.continuation_label(["continues_next"]), ui.continuation_label([])):
        assert "not part of the quote" in label


def test_notice_lines_are_the_notes_for_an_answer_and_the_message_otherwise() -> None:
    assert ui.notice_lines(answer()) == ["Quoted from the book. Verify against current labeling."]
    assert ui.notice_lines(other("refused", "No.")) == ["No."]
    assert ui.notice_lines(other("no_answer", message=None)) == []


def test_alternates_heading_counts_the_passages() -> None:
    assert "1 more passage " in ui.alternates_heading(1)
    assert "2 more passages" in ui.alternates_heading(2)


def test_trace_rows_show_distance_page_and_the_cutoff_test() -> None:
    rows = ui.trace_rows(TRACE)
    assert rows[0] == {
        "chunk": "c1",
        "distance": 0.312,
        "page": "eBook p. 5 (PDF 15)",
        "within cutoff": True,
    }
    assert rows[1]["page"] == "PDF 40" and rows[1]["within cutoff"] is False


def test_why_summary_names_the_rule_and_the_cutoff() -> None:
    fired = other(
        "refused", trace={**TRACE, "hits": [], "rule_name": "r3", "reason_code": "patient_specific"}
    )
    lines = ui.why_summary(fired)
    assert "Result: refused" in lines
    assert "Rule that fired: r3 (patient_specific)" in lines
    assert any("Cutoff: 0.5" in line for line in lines) and "No search was run." in lines
    assert "No hits." in ui.why_summary(other("no_answer"))


# --- talking to the API -----------------------------------------------------------------


def test_ask_api_returns_the_response(monkeypatch) -> None:
    sent = {}

    def post(url, json, timeout):
        sent.update(url=url, json=json)
        return FakeReply(200, answer())

    monkeypatch.setattr(httpx, "post", post)
    response, problem = ui.ask_api("What is it?", "http://api")
    assert problem is None and response["status"] == "answer"
    assert sent == {"url": "http://api/ask", "json": {"question": "What is it?"}}


def test_ask_api_does_not_send_an_empty_question(monkeypatch) -> None:
    monkeypatch.setattr(httpx, "post", lambda *a, **k: pytest.fail("must not send"))
    assert ui.ask_api("   ") == (None, ui.EMPTY_QUESTION)


def test_ask_api_explains_a_422(monkeypatch) -> None:
    monkeypatch.setattr(httpx, "post", lambda *a, **k: FakeReply(422))
    assert ui.ask_api("x") == (None, ui.BAD_QUESTION)
    assert "1000" in ui.BAD_QUESTION


def test_ask_api_reports_another_error_code(monkeypatch) -> None:
    monkeypatch.setattr(httpx, "post", lambda *a, **k: FakeReply(500))
    assert ui.ask_api("x") == (None, "The API returned an error (code 500).")


def test_ask_api_says_how_to_start_the_api_when_it_is_down(monkeypatch) -> None:
    def refuse(*args, **kwargs):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(httpx, "post", refuse)
    response, problem = ui.ask_api("x")
    assert response is None and "uvicorn app.main:app" in problem


def test_check_health_reads_the_reply_or_reports_the_api_down(monkeypatch) -> None:
    monkeypatch.setattr(httpx, "get", lambda *a, **k: FakeReply(200, {"index_ready": True}))
    assert ui.check_health("http://api") == ({"index_ready": True}, None)

    def refuse(*args, **kwargs):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(httpx, "get", refuse)
    assert ui.check_health("http://api") == (None, ui.API_DOWN)
    monkeypatch.setattr(httpx, "get", lambda *a, **k: FakeReply(500))
    assert ui.check_health("http://api") == (None, ui.API_DOWN)


# --- the page, run with Streamlit's test runner and a fake API --------------------------


def fake_api(
    monkeypatch, health: dict | None, reply: dict | None = None, status: int = 200
) -> None:
    def get(*args, **kwargs):
        if health is None:
            raise httpx.ConnectError("refused")
        return FakeReply(200, health)

    monkeypatch.setattr(httpx, "get", get)
    monkeypatch.setattr(httpx, "post", lambda *a, **k: FakeReply(status, reply))


READY = {"index_ready": True, "collection": "c", "chunks": 5, "scope": "slice"}


def page() -> AppTest:
    return AppTest.from_file(SCRIPT, default_timeout=10).run()


def texts(elements) -> list[str]:
    return [e.value for e in elements]


def test_the_page_shows_the_composer_the_starters_and_the_footer(monkeypatch) -> None:
    fake_api(monkeypatch, READY)
    at = page()
    assert not at.exception and at.title[0].value == "Clinic Reference Assistant"
    assert at.chat_input[0].placeholder == ui.COMPOSER_HINT
    assert not at.text_input  # the old question box is gone
    assert ui.NOT_MEDICAL_ADVICE in texts(at.caption)
    assert not at.error and not at.warning


def test_the_page_says_when_the_api_is_not_running_and_keeps_the_form(monkeypatch) -> None:
    fake_api(monkeypatch, None)
    at = page()
    assert ui.API_DOWN in texts(at.error) and at.chat_input


def test_the_page_warns_when_the_index_is_not_ready(monkeypatch) -> None:
    fake_api(monkeypatch, {**READY, "index_ready": False})
    assert any("not ready" in w for w in texts(page().warning))


def ask(at: AppTest, question: str) -> AppTest:
    return at.chat_input[0].set_value(question).run()


def test_an_empty_submit_shows_a_hint_and_sends_nothing(monkeypatch) -> None:
    fake_api(monkeypatch, READY)
    monkeypatch.setattr(httpx, "post", lambda *a, **k: pytest.fail("must not send"))
    at = ask(page(), "   ")
    assert ui.EMPTY_QUESTION in texts(at.info)


def test_an_answer_shows_the_framing_the_notes_the_raw_text_and_the_why_panel(monkeypatch) -> None:
    fake_api(
        monkeypatch,
        READY,
        answer(continuation="Next page text.", warnings=["dose", "continues_next"]),
    )
    at = ask(page(), "What is the dose?")
    assert not at.exception
    assert "**From Test Book, eBook p. 5 (PDF 15):**" in texts(at.markdown)
    assert "Quoted from the book. Verify against current labeling." in texts(at.warning)
    assert "Citation: Test Book, eBook p. 5 (PDF 15)" in texts(at.caption)
    assert "Continued on the next page (not part of the quote)" in texts(at.caption)
    labels = [e.label for e in at.expander]
    assert "Show raw page text" in labels and "Why this result" in labels
    assert at.caption[-1].value == ui.NOT_MEDICAL_ADVICE


PASSAGE = {
    "framing": "From Test Book, eBook p. 9 (PDF 19):",
    "quote": "Second passage with 3 mg * of a drug.",
    "citation": {"doc_name": "Test Book", "page_label": "9", "pdf_page": 19},
    "warnings": ["dose", "continues_prev"],
    "notes": ["A note for the second passage."],
    "continuation": "End of the previous page.",
    "placeholders": [],
}


def test_alternates_are_shown_under_the_answer_with_their_own_citation_and_notes(
    monkeypatch,
) -> None:
    fake_api(monkeypatch, READY, answer(alternates=[PASSAGE, {**PASSAGE, "continuation": None}]))
    at = ask(page(), "What is the dose?")
    assert not at.exception
    assert f"**{ui.alternates_heading(2)}**" in texts(at.markdown)
    assert "Citation: Test Book, eBook p. 9 (PDF 19)" in texts(at.caption)
    assert "A note for the second passage." in texts(at.warning)
    assert "From the end of the previous page (not part of the quote)" in texts(at.caption)


def test_an_answer_without_alternates_shows_no_extra_heading(monkeypatch) -> None:
    fake_api(monkeypatch, READY, answer())
    at = ask(page(), "What is the dose?")
    assert not at.exception
    assert not any("more passage" in value for value in texts(at.markdown))


def test_each_other_status_shows_its_own_box(monkeypatch) -> None:
    cases = {
        "no_answer": lambda at: at.info,
        "refused": lambda at: at.warning,
        "emergency": lambda at: at.error,
        "unavailable": lambda at: at.error,
    }
    for status, box in cases.items():
        fake_api(monkeypatch, READY, other(status, f"message for {status}"))
        at = ask(page(), "A question")
        assert f"message for {status}" in texts(box(at)), status
        assert "Why this result" in [e.label for e in at.expander]
        assert at.caption[-1].value == ui.NOT_MEDICAL_ADVICE


def test_an_emergency_shows_no_quote_block(monkeypatch) -> None:
    fake_api(monkeypatch, READY, other("emergency", "Contact a clinician now."))
    at = ask(page(), "He is not breathing")
    assert not any("Citation:" in c for c in texts(at.caption))


def test_a_422_from_the_api_shows_the_length_message(monkeypatch) -> None:
    fake_api(monkeypatch, READY, {}, status=422)
    at = ask(page(), "something")
    assert ui.BAD_QUESTION in texts(at.error)


# --- the re-ranker in the "Why" panel -----------------------------------------------------

RERANKED = {
    **TRACE,
    "gate": "rerank",
    "cutoff": 1.75,
    "hits": [
        {"id": "c1", "distance": 0.5, "page_label": "5", "pdf_page": 15, "score": 3.456},
        {"id": "c2", "distance": 0.2, "page_label": "", "pdf_page": 40, "score": 0.5},
    ],
}


def test_trace_rows_show_the_score_and_test_it_against_the_cutoff_when_reranked() -> None:
    rows = ui.trace_rows(RERANKED)
    assert rows[0] == {
        "chunk": "c1",
        "distance": 0.5,
        "page": "eBook p. 5 (PDF 15)",
        "score": 3.46,
        "within cutoff": True,
    }
    assert rows[1]["score"] == 0.5 and rows[1]["within cutoff"] is False


def test_why_summary_names_the_gate() -> None:
    reranked = ui.why_summary(other("answer", trace=RERANKED))
    assert any(line.startswith("Gate: re-ranker score") for line in reranked)
    assert any("Cutoff: 1.75" in line for line in reranked)
    cosine = ui.why_summary(other("answer"))
    assert any(line.startswith("Gate: cosine distance") for line in cosine)


def test_why_summary_names_the_model_and_the_fallback() -> None:
    chosen = {**TRACE, "selector": "llm", "llm_model": "m/x", "chosen_id": "c1"}
    assert any(
        "Chosen by the model m/x: c1" in line
        for line in ui.why_summary(other("answer", trace=chosen))
    )
    failed = {**TRACE, "selector": "llm_failed", "selector_error": "timeout"}
    lines = ui.why_summary(other("answer", trace=failed))
    assert any("model call failed (timeout)" in line and "retrieval only" in line for line in lines)
    assert not any("model" in line for line in ui.why_summary(other("answer")))


def test_why_summary_explains_a_withheld_question() -> None:
    trace = {**TRACE, "selector": "withheld", "selector_error": "patient_details"}
    lines = ui.why_summary(other("answer", trace=trace))
    assert any("not sent to the model" in line and "retrieval only" in line for line in lines)


def test_the_api_address_comes_from_the_shell_then_the_env_file_then_the_default(
    tmp_path, monkeypatch
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("CLINIC_API_URL=http://127.0.0.1:9000\nOPENROUTER_API_KEY=sk-secret\n")
    monkeypatch.delenv("CLINIC_API_URL", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    assert ui.api_url_setting(env_file) == "http://127.0.0.1:9000"
    monkeypatch.setenv("CLINIC_API_URL", "http://127.0.0.1:9100")
    assert ui.api_url_setting(env_file) == "http://127.0.0.1:9100"
    monkeypatch.delenv("CLINIC_API_URL")
    assert ui.api_url_setting(tmp_path / "missing.env") == ui.DEFAULT_API_URL


def test_reading_the_env_file_never_puts_a_key_into_the_environment(tmp_path, monkeypatch) -> None:
    import os

    env_file = tmp_path / ".env"
    env_file.write_text("OPENROUTER_API_KEY=sk-secret\n")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    ui.api_url_setting(env_file)
    assert "OPENROUTER_API_KEY" not in os.environ


def test_the_start_hint_names_the_port_of_the_api_address() -> None:
    assert f"--port {ui.urlparse(ui.API_URL).port or 8001}" in ui.START_API


def test_why_summary_shows_the_time_and_its_stages() -> None:
    timed = {**TRACE, "total_ms": 58.2, "search_ms": 39.3, "rerank_ms": 20.5}
    assert "Time: 58 ms (search 39, re-rank 20 ms)" in ui.why_summary(other("answer", trace=timed))
    only_total = {**TRACE, "total_ms": 1.2}
    assert "Time: 1 ms" in ui.why_summary(other("refused", trace=only_total))
    assert not any(line.startswith("Time:") for line in ui.why_summary(other("answer")))


def test_the_online_model_notice_shows_only_when_the_model_is_on() -> None:
    notice = ui.online_model_notice({"selector": "llm"})
    assert notice is not None and "OpenRouter" in notice and "patient" in notice
    assert ui.online_model_notice({"selector": "local"}) is None
    assert ui.online_model_notice({}) is None
    assert ui.online_model_notice(None) is None


def test_the_query_rewrite_notice_discloses_the_extra_question_request() -> None:
    notice = ui.online_model_notice({"selector": "local", "query_rewrite": True})
    assert notice is not None and "question is also sent" in notice and "OpenRouter" in notice


# --- the online reader ------------------------------------------------------------------

READER_TRACE = {
    **TRACE,
    "gate": "reader",
    "reader": "openrouter",
    "reader_error": None,
    "reader_queries": 2,
    "reader_pool": 9,
    "reader_cited": 2,
    "llm_model": "google/gemini-3.1-flash-lite",
    "plan_ms": 800.0,
    "read_ms": 1500.0,
    "total_ms": 2400.0,
    "hits": [{"id": "c1", "distance": 0.3, "page_label": "5", "pdf_page": 15, "score": 3.2}],
}


def written(**changes) -> dict:
    fields = {"answer": "Give 5 mg daily <b>with food</b>.", "answer_gaps": None}
    fields.update(changes)
    return answer(trace=READER_TRACE, **fields)


def test_the_reader_notice_names_openrouter_the_passages_and_the_limits_of_the_promise() -> None:
    notice = ui.online_model_notice({"selector": "local", "reader": "openrouter"})
    assert notice == ui.READER_NOTICE
    for phrase in ("OpenRouter", "12 passages", "patient details", "not a guarantee"):
        assert phrase in notice
    assert ui.online_model_notice({"selector": "local", "reader": "local"}) is None


def test_the_notices_stack_when_several_online_features_are_on() -> None:
    both = ui.online_model_notice({"selector": "llm", "reader": "openrouter"})
    assert ui.ONLINE_MODEL_NOTICE in both and ui.READER_NOTICE in both


def test_the_heading_under_a_written_answer_says_the_passages_were_used() -> None:
    assert (
        ui.alternates_heading(2, used_by_answer=True)
        == "Also used for this answer: 2 more passages"
    )
    assert ui.alternates_heading(1, used_by_answer=True).endswith("1 more passage")
    assert "lower in the ranking" in ui.alternates_heading(2)


def test_why_summary_describes_the_reader_in_each_state() -> None:
    lines = ui.why_summary(written())
    assert any(
        "written by google/gemini-3.1-flash-lite from 9 passages (2 used)" in x for x in lines
    )
    assert any("online reader decides" in x for x in lines)
    assert any("plan 800" in x and "read 1500" in x for x in lines)
    states = {
        "no_answer": "found no answer in 9 passages",
        "withheld": "not sent to the online reader",
        "failed": "online reader failed (rate_limit)",
        "unverified": "held a number that its source passages do not",
    }
    for state, phrase in states.items():
        trace = {**READER_TRACE, "reader": state, "reader_error": "rate_limit"}
        assert any(phrase in x for x in ui.why_summary(other("answer", trace=trace))), state
    plan_failed = {**READER_TRACE, "reader_error": "plan_timeout"}
    assert any(
        "planner failed (timeout)" in x for x in ui.why_summary(other("answer", trace=plan_failed))
    )
    assert ui.reader_lines(TRACE) == []  # the reader was not used


def test_trace_rows_show_scores_under_the_reader_gate() -> None:
    row = ui.trace_rows(READER_TRACE)[0]
    assert row["score"] == 3.2 and row["within cutoff"] is True


def test_a_written_answer_is_shown_escaped_above_its_sources(monkeypatch) -> None:
    fake_api(monkeypatch, {**READY, "reader": "openrouter"}, written())
    at = ask(page(), "What is the dose?")
    assert not at.exception
    html_blocks = [e.value for e in at.get("html")]
    assert any("Give 5 mg daily &lt;b&gt;with food&lt;/b&gt;." in b for b in html_blocks)
    assert not any("<b>with food</b>" in b for b in html_blocks)  # nothing in it is read as markup
    assert ui.WRITTEN_BY_MODEL in texts(at.caption)
    assert "**Source passages from the book**" in texts(at.markdown)
    assert "**From Test Book, eBook p. 5 (PDF 15):**" in texts(at.markdown)
    assert ui.READER_NOTICE in texts(at.warning)
    assert at.caption[-1].value == ui.NOT_MEDICAL_ADVICE


def test_a_brand_name_note_is_shown_under_the_written_answer(monkeypatch) -> None:
    note = "You asked about Zyvox; the book calls it linezolid."
    fake_api(monkeypatch, READY, written(name_notes=[note]))
    at = ask(page(), "What is the Zyvox dose?")
    assert note in texts(at.caption)
    captions = texts(at.caption)
    assert captions.index(note) < captions.index(ui.WRITTEN_BY_MODEL)


def test_no_name_note_is_shown_when_there_is_none(monkeypatch) -> None:
    fake_api(monkeypatch, READY, written())
    at = ask(page(), "What is the dose?")
    assert not any("You asked about" in c for c in texts(at.caption))


def test_what_the_book_does_not_cover_is_shown(monkeypatch) -> None:
    fake_api(monkeypatch, READY, written(answer_gaps="the dose for children"))
    at = ask(page(), "What is the dose?")
    assert ui.GAPS_LABEL + "the dose for children" in texts(at.info)


def chunk(pdf_page: int, quote: str, **changes) -> dict:
    """A source passage on the given page (the label is the page minus 10, as in the real book)."""
    citation = {"doc_name": "Test Book", "page_label": str(pdf_page - 10), "pdf_page": pdf_page}
    return {**PASSAGE, "quote": quote, "citation": citation, "continuation": None, **changes}


def test_extra_sources_are_headed_as_used_by_the_answer(monkeypatch) -> None:
    fake_api(monkeypatch, READY, written(alternates=[PASSAGE]))
    at = ask(page(), "What is the dose?")
    assert (
        ui.extra_sources_label([PASSAGE]) == "Also used for this answer: 1 more passage (on 1 page)"
    )
    assert [e.label for e in at.expander if e.label.startswith("Also used")] == [
        ui.extra_sources_label([PASSAGE])
    ]
    assert "A note for the second passage." in texts(at.warning)


def test_the_label_counts_passages_and_pages() -> None:
    passages = [chunk(448, "a"), chunk(446, "b"), chunk(448, "c"), chunk(450, "d")]
    assert (
        ui.extra_sources_label(passages)
        == "Also used for this answer: 4 more passages (on 3 pages)"
    )


def test_passages_are_grouped_by_page_in_page_order_keeping_each_pages_order() -> None:
    passages = [
        chunk(448, "first-448"),
        chunk(446, "only-446"),
        chunk(448, "second-448"),
        chunk(450, "x"),
    ]
    groups = ui.pages_in_order(passages)
    assert [c["pdf_page"] for c, _ in groups] == [446, 448, 450]
    assert [p["quote"] for p in groups[1][1]] == ["first-448", "second-448"]
    assert sum(len(g) for _, g in groups) == len(passages)  # nothing is dropped


def test_the_extra_sources_are_folded_one_heading_per_page_in_page_order(monkeypatch) -> None:
    extras = [chunk(448, "first-448"), chunk(446, "only-446"), chunk(448, "second-448")]
    fake_api(monkeypatch, READY, written(alternates=extras))
    at = ask(page(), "What is the dose?")
    box = next(e for e in at.expander if e.label.startswith("Also used"))
    assert box.proto.expanded is False  # folded until opened
    cards = [h for h in texts(at.get("html")) if 'class="orca-source"' in h]
    assert len(cards) == 2  # one card per page, not per chunk
    assert 'orca-badge">2</span>' in cards[0] and "eBook p. 436 (PDF 446)" in cards[0]
    assert 'orca-badge">3</span>' in cards[1] and "eBook p. 438 (PDF 448)" in cards[1]
    quotes = [h for h in texts(at.get("html")) if "-446" in h or "-448" in h]
    assert [h.removeprefix("<blockquote>").removesuffix("</blockquote>") for h in quotes] == [
        "only-446",
        "first-448",
        "second-448",
    ]


def test_the_same_note_is_shown_once_per_page(monkeypatch) -> None:
    same = {"notes": ["Check the book at eBook p. 438 (PDF 448)."]}
    extras = [chunk(448, "one", **same), chunk(448, "two", **same), chunk(446, "three", **same)]
    fake_api(monkeypatch, READY, written(alternates=extras))
    at = ask(page(), "What is the dose?")
    shown = [w for w in texts(at.warning) if w == same["notes"][0]]
    assert len(shown) == 2  # once for page 446 and once for page 448, not three times


def test_without_a_written_answer_the_other_finds_are_not_folded(monkeypatch) -> None:
    fake_api(monkeypatch, READY, answer(alternates=[PASSAGE]))
    at = ask(page(), "What is the dose?")
    assert f"**{ui.alternates_heading(1)}**" in texts(at.markdown)
    assert not any(e.label.startswith("Also used") for e in at.expander)


def test_a_plain_answer_has_no_written_block(monkeypatch) -> None:
    fake_api(monkeypatch, READY, answer())
    at = ask(page(), "What is the dose?")
    assert ui.WRITTEN_BY_MODEL not in texts(at.caption)
    assert "**Source passages from the book**" not in texts(at.markdown)


def test_a_failed_reader_says_the_stored_quote_is_shown(monkeypatch) -> None:
    failed = {**READER_TRACE, "reader": "failed", "reader_error": "rate_limit"}
    fake_api(monkeypatch, READY, answer(trace=failed))
    at = ask(page(), "What is the dose?")
    assert "The online reader could not be used, so this is the stored-quote result." in texts(
        at.caption
    )


def test_a_reader_no_answer_shows_the_info_box(monkeypatch) -> None:
    trace = {**READER_TRACE, "reader": "no_answer", "hits": []}
    fake_api(monkeypatch, READY, other("no_answer", "I could not find that.", trace=trace))
    at = ask(page(), "Something else")
    assert "I could not find that." in texts(at.info)


# --- the Orca look: style helpers, the thread, starters, new chat --------------------------


from ui import orca_style


def test_the_palette_follows_the_theme() -> None:
    light, dark = orca_style.tokens("light"), orca_style.tokens("dark")
    assert "--bg:246 247 251" in light and "--bg:9 11 20" in dark
    assert orca_style.tokens(None) == light  # unknown means light


def test_the_stylesheet_holds_the_palette_and_the_rules() -> None:
    sheet = orca_style.stylesheet("dark")
    assert sheet.startswith("<style>") and sheet.endswith("</style>")
    assert "--surface:17 21 36" in sheet and ".orca-bubble" in sheet
    assert "prefers-reduced-motion" in sheet


def test_what_a_person_typed_is_escaped_in_every_html_helper() -> None:
    nasty = '<img src=x onerror="alert(1)"> & "quotes"'
    for built in (
        orca_style.user_bubble_html(nasty),
        orca_style.source_html(2, nasty, nasty),
        orca_style.history_html([nasty]),
        orca_style.status_html([(nasty, True)]),
        orca_style.brand_html(nasty, nasty),
        orca_style.assistant_head_html(nasty),
    ):
        assert "<img" not in built and "&lt;img" in built


def test_the_history_is_shortened() -> None:
    assert "x" * 81 not in orca_style.history_html(["x" * 200])


def test_every_starter_question_passes_the_policy_rules() -> None:
    assert len(orca_style.STARTERS) == 4
    for question, hint in orca_style.STARTERS:
        assert policy.check_question(question).kind == policy.OK and hint
        assert len(question) <= ui.QUESTION_MAX_CHARS


def test_the_empty_page_shows_the_hero_and_four_starters(monkeypatch) -> None:
    fake_api(monkeypatch, READY)
    at = page()
    assert any('class="orca-hero"' in h for h in texts(at.get("html")))
    starters = sorted(b.key for b in at.button if b.key.startswith("starter-"))
    assert starters == [f"starter-{n}" for n in range(4)]


def test_a_starter_asks_its_question(monkeypatch) -> None:
    sent = []
    fake_api(monkeypatch, READY, answer())
    monkeypatch.setattr(
        httpx, "post", lambda url, json=None, **k: sent.append(json) or FakeReply(200, answer())
    )
    at = page()
    at = at.button(key="starter-1").click().run()
    assert sent == [{"question": orca_style.STARTERS[1][0]}]
    assert not any(
        'class="orca-hero"' in h for h in texts(at.get("html"))
    )  # the hero gives way to the thread
    assert any(
        html.escape(orca_style.STARTERS[1][0]) in h for h in texts(at.get("html"))
    )  # shown as a bubble


def test_the_question_is_shown_as_an_escaped_bubble(monkeypatch) -> None:
    fake_api(monkeypatch, READY, answer())
    at = ask(page(), "<b>bold</b> dose?")
    bubbles = [h for h in texts(at.get("html")) if 'class="orca-bubble"' in h]
    assert len(bubbles) == 1 and "&lt;b&gt;bold&lt;/b&gt; dose?" in bubbles[0]
    assert "<b>bold</b>" not in bubbles[0]


def test_each_question_adds_a_turn_and_the_sidebar_lists_them(monkeypatch) -> None:
    fake_api(monkeypatch, READY, answer())
    at = ask(page(), "first question")
    at = ask(at, "second question")
    assert len(at.session_state["thread"]) == 2
    bubbles = [h for h in texts(at.get("html")) if 'class="orca-bubble"' in h]
    assert len(bubbles) == 2 and "first question" in bubbles[0] and "second question" in bubbles[1]
    history = [h for h in texts(at.get("html")) if 'class="orca-history"' in h]
    assert len(history) == 1 and "first question" in history[0] and "second question" in history[0]


def test_new_chat_clears_the_thread_and_brings_back_the_hero(monkeypatch) -> None:
    fake_api(monkeypatch, READY, answer())
    at = ask(page(), "a question")
    assert at.session_state["thread"]
    at = at.button(key="new").click().run()
    assert at.session_state["thread"] == []
    assert any('class="orca-hero"' in h for h in texts(at.get("html")))


def test_a_failed_request_is_shown_inside_its_reply(monkeypatch) -> None:
    fake_api(monkeypatch, READY)
    monkeypatch.setattr(
        httpx, "post", lambda *a, **k: (_ for _ in ()).throw(httpx.ConnectError("x"))
    )
    at = ask(page(), "a question")
    assert ui.API_DOWN in texts(at.error)
    assert at.session_state["thread"][0]["problem"] == ui.API_DOWN


def test_the_sidebar_says_what_is_on(monkeypatch) -> None:
    fake_api(monkeypatch, {**READY, "reader": "openrouter", "selector": "local"})
    status = [h for h in texts(page().get("html")) if 'class="orca-status"' in h]
    assert len(status) == 1 and "5 passages" in status[0] and "online reader on" in status[0]
    fake_api(monkeypatch, READY)
    status = [h for h in texts(page().get("html")) if 'class="orca-status"' in h]
    assert "online reader on" not in status[0]


def test_the_style_sheet_is_added_once_per_page(monkeypatch) -> None:
    fake_api(monkeypatch, READY)
    sheets = [h for h in texts(page().get("html")) if h.startswith("<style>")]
    assert len(sheets) == 1
