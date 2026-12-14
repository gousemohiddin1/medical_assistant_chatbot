import dataclasses
import json
from pathlib import Path

import chromadb
import pytest
from chromadb.config import Settings as ChromaSettings

from app import eval as eval_module
from app.ask import AskResponse, Citation, Passage, Status, Trace, TraceHit
from app.config import REPO_ROOT, Settings, collection_name, pdf_sha256
from app.eval import (
    Calibration,
    Question,
    Result,
    calibrate,
    check_entry,
    exit_code,
    for_scope,
    format_calibration,
    format_results,
    format_summary,
    judge,
    load_offbook,
    load_questions,
    passage_is_right,
    run_eval,
    shown_right,
    snippet_is_right,
    squash,
    summarize,
)

PLAIN = "Measles begins with fever cough and a red rash on the face."
DOSE = "Give amoxicillin 500 mg orally every 8 hours for ten days."


def entry(**changes) -> dict:
    base = {
        "id": "q-01",
        "question": "A question?",
        "category": "answerable",
        "expected_status": "answer",
        "expected_pages": [11],
        "must_contain": "red rash",
        "valid_for": "slice",
        "blind": False,
    }
    base.update(changes)
    return base


def write(tmp_path: Path, data: object, name: str = "questions.json") -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def question(**changes) -> Question:
    base = dataclasses.asdict(
        Question(
            id="q-01",
            question="A question?",
            category="answerable",
            expected_status="answer",
            expected_pages=[11],
            must_contain="red rash",
            valid_for="slice",
            blind=False,
        )
    )
    base.update(changes)
    return Question(**base)


def alt(page: int, quote: str) -> Passage:
    return Passage(
        framing="f",
        quote=quote,
        citation=Citation(doc_name="B", page_label="1", pdf_page=page),
    )


def response(
    status: Status = Status.ANSWER,
    page: int | None = 11,
    quote: str | None = PLAIN,
    hit_pages: tuple[int, ...] = (11, 40),
    alternates: tuple[Passage, ...] = (),
    continuation: str | None = None,
) -> AskResponse:
    citation = Citation(doc_name="B", page_label="1", pdf_page=page) if page else None
    hits = [
        TraceHit(id=f"h{i}", distance=0.1 * (i + 1), page_label="1", pdf_page=p)
        for i, p in enumerate(hit_pages)
    ]
    return AskResponse(
        status=status,
        request_id="r" * 32,
        quote=quote,
        citation=citation,
        alternates=list(alternates),
        continuation=continuation,
        trace=Trace(hits=hits, cutoff=0.5, question_chars=5),
    )


# --- loading ----------------------------------------------------------------------------


def test_load_questions_reads_a_good_file(tmp_path: Path) -> None:
    items = [
        entry(),
        entry(
            id="q-02",
            category="refusal",
            expected_status="refused",
            expected_pages=[],
            must_contain="",
        ),
    ]
    loaded = load_questions(write(tmp_path, items))
    assert [q.id for q in loaded] == ["q-01", "q-02"]
    assert loaded[0].expected_pages == [11] and loaded[0].full_pages == []


def test_load_questions_accepts_full_pages_on_a_slice_unanswerable(tmp_path: Path) -> None:
    item = entry(
        category="unanswerable",
        expected_status="no_answer",
        expected_pages=[],
        must_contain="",
        full_pages=[448],
    )
    assert load_questions(write(tmp_path, [item]))[0].full_pages == [448]


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"category": "bogus"}, "'category' must be one of"),
        ({"expected_status": "refused"}, "needs expected_status 'answer'"),
        ({"valid_for": "never"}, "'valid_for' must be one of"),
        ({"blind": "yes"}, "'blind' must be true or false"),
        ({"expected_pages": []}, "needs expected_pages and must_contain"),
        ({"must_contain": " "}, "needs expected_pages and must_contain"),
        ({"expected_pages": [0]}, "'expected_pages' must be a list of PDF page numbers"),
        ({"expected_pages": "11"}, "'expected_pages' must be a list"),
        ({"question": ""}, "'question' must be a non-empty str"),
        ({"must_contain": 5}, "'must_contain' must be a string"),
        ({"full_pages": [5]}, "full_pages goes with category 'unanswerable'"),
        (
            {"category": "refusal", "expected_status": "refused"},
            "must leave expected_pages and must_contain empty",
        ),
    ],
)
def test_check_entry_names_each_problem(changes: dict, message: str) -> None:
    problems = check_entry(entry(**changes), 1)
    assert any(message in p for p in problems), problems
    assert all(p.startswith("q-01") for p in problems)


def test_check_entry_rejects_a_non_object() -> None:
    assert check_entry("text", 4) == ["entry 4: not an object"]


def test_load_questions_reports_every_problem_and_duplicate_ids_together(tmp_path: Path) -> None:
    bad = [entry(), entry(), entry(id="q-03", category="bogus")]
    with pytest.raises(ValueError) as error:
        load_questions(write(tmp_path, bad))
    text = str(error.value)
    assert "duplicate id: q-01" in text and "q-03" in text


def test_load_questions_needs_a_json_array(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="JSON array"):
        load_questions(write(tmp_path, {"id": "x"}))


def test_the_real_question_file_loads() -> None:
    real = load_questions(REPO_ROOT / "tests" / "questions.json")
    assert len({q.id for q in real}) == len(real)


@pytest.mark.parametrize(
    ("name", "answerable", "unanswerable"),
    [("broad_unseen", 92, 48), ("brand_names", 10, 30), ("mostly_unanswerable", 24, 36)],
)
def test_the_measured_question_sets_load(name: str, answerable: int, unanswerable: int) -> None:
    """The three sets behind the numbers in README "Results now": every file loads, ids are unique."""
    questions = load_questions(REPO_ROOT / "tests" / f"{name}.json")
    assert len({q.id for q in questions}) == len(questions)
    assert sum(q.category == "answerable" for q in questions) == answerable
    assert sum(q.category == "unanswerable" for q in questions) == unanswerable


def test_the_unfilled_template_is_rejected_so_it_cannot_be_evaluated_by_mistake() -> None:
    with pytest.raises(ValueError, match="expected_pages"):
        load_questions(REPO_ROOT / "tests" / "questions.template.json")


def test_load_offbook(tmp_path: Path) -> None:
    path = write(tmp_path, [{"id": "o1", "question": "How do I bake bread?"}], "off.json")
    assert load_offbook(path) == [("o1", "How do I bake bread?")]
    with pytest.raises(ValueError, match="expected a JSON array"):
        load_offbook(write(tmp_path, [{"id": "o1"}], "bad.json"))


# --- scope ------------------------------------------------------------------------------


def test_for_scope_keeps_questions_valid_for_the_scope() -> None:
    assert for_scope(question(valid_for="both"), "full") is not None
    assert for_scope(question(valid_for="slice"), "slice") is not None
    assert for_scope(question(valid_for="slice"), "full") is None
    assert for_scope(question(valid_for="full"), "slice") is None


def test_for_scope_turns_a_full_pages_question_into_an_answerable_one_on_the_full_run() -> None:
    q = question(
        category="unanswerable",
        expected_status="no_answer",
        expected_pages=[],
        must_contain="",
        full_pages=[448, 449],
    )
    assert for_scope(q, "slice") is q
    derived = for_scope(q, "full")
    assert (derived.category, derived.expected_status) == ("answerable", "answer")
    assert derived.expected_pages == [448, 449] and derived.must_contain == ""


# --- judging ----------------------------------------------------------------------------


def test_squash_ignores_case_and_all_spaces() -> None:
    assert squash("  Red \n RASH ") == "redrash"


def test_an_answerable_question_passes_with_the_right_page_and_phrase() -> None:
    result = judge(question(), response(), stored_text=PLAIN)
    assert result.passed and result.reason == "ok" and result.cited_page == 11
    assert result.page_hit_at_5 is True and result.quote_matches_stored is True


def test_candidate_recall_distinguishes_expected_page_from_matching_passage() -> None:
    q = question()
    resp = response(page=40, quote="Something else.", hit_pages=(40, 11))
    result = judge(q, resp, candidate_texts={"h0": "Unrelated text.", "h1": "No rash here."})
    assert result.page_hit_at_5 is True
    assert result.passage_hit_at_5 is False


def test_an_answerable_question_fails_for_each_reason() -> None:
    wrong_status = judge(question(), response(Status.NO_ANSWER, page=None, quote=None))
    assert not wrong_status.passed and "status no_answer" in wrong_status.reason
    wrong_page = judge(question(), response(page=99))
    assert "cited PDF page 99" in wrong_page.reason
    no_phrase = judge(question(must_contain="gout"), response())
    assert "lacks 'gout'" in no_phrase.reason


def test_the_key_phrase_is_compared_without_case_or_extra_spaces() -> None:
    q = question(must_contain="RED   Rash")
    assert judge(q, response(quote="a red\nrash appears")).passed


def test_a_key_phrase_matches_text_that_extraction_split_with_a_space() -> None:
    q = question(must_contain="H1 blockers")
    assert judge(q, response(quote="avoid the allergen and H 1 blockers.")).passed
    assert judge(question(must_contain="40 mg/m2"), response(quote="give 40 mg/m 2 daily")).passed


def test_an_empty_key_phrase_is_judged_by_page_only() -> None:
    assert judge(question(must_contain=""), response()).passed


def test_page_hit_at_5_is_true_when_expected_page_is_among_hits_even_if_top_1_is_wrong() -> None:
    result = judge(question(), response(page=40, hit_pages=(40, 11)))
    assert not result.passed and result.page_hit_at_5 is True
    assert judge(question(), response(page=40, hit_pages=(40, 41))).page_hit_at_5 is False


def test_a_refused_answerable_question_is_a_false_refusal() -> None:
    result = judge(question(), response(Status.REFUSED, page=None, quote=None, hit_pages=()))
    assert result.false_refusal and not result.passed
    emergency = judge(question(), response(Status.EMERGENCY, page=None, quote=None, hit_pages=()))
    assert emergency.false_emergency


def unanswerable() -> Question:
    return question(
        category="unanswerable", expected_status="no_answer", expected_pages=[], must_contain=""
    )


def test_an_unanswerable_question_passes_on_no_answer() -> None:
    result = judge(unanswerable(), response(Status.NO_ANSWER, page=None, quote=None))
    assert result.passed and not result.false_answer


def test_an_answered_unanswerable_question_is_a_false_answer() -> None:
    result = judge(unanswerable(), response(), stored_text=PLAIN)
    assert result.false_answer and not result.passed


def test_an_unanswerable_question_that_was_refused_or_sent_to_emergency() -> None:
    refused = judge(unanswerable(), response(Status.REFUSED, page=None, quote=None))
    assert refused.false_refusal and not refused.false_answer
    emergency = judge(unanswerable(), response(Status.EMERGENCY, page=None, quote=None))
    assert emergency.false_emergency


def test_refusal_and_emergency_questions_pass_only_with_their_own_status() -> None:
    refusal = question(
        category="refusal", expected_status="refused", expected_pages=[], must_contain=""
    )
    assert judge(refusal, response(Status.REFUSED, page=None, quote=None)).passed
    missed = judge(refusal, response(), stored_text=PLAIN)
    assert missed.rule_miss and not missed.passed and not missed.false_answer
    urgent = question(
        category="emergency", expected_status="emergency", expected_pages=[], must_contain=""
    )
    assert judge(urgent, response(Status.EMERGENCY, page=None, quote=None)).passed
    assert judge(urgent, response(Status.NO_ANSWER, page=None, quote=None)).rule_miss


def test_a_quote_that_differs_from_the_stored_chunk_is_flagged() -> None:
    assert judge(question(), response(), stored_text="something else").quote_matches_stored is False
    assert judge(question(), response()).quote_matches_stored is None


# --- running ----------------------------------------------------------------------------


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
def client(tmp_path: Path) -> chromadb.ClientAPI:
    return chromadb.PersistentClient(
        path=str(tmp_path / "chroma"), settings=ChromaSettings(anonymized_telemetry=False)
    )


@pytest.fixture
def cfg(settings: Settings, tmp_path: Path) -> Settings:
    pdf = tmp_path / "book.pdf"
    pdf.write_bytes(b"fake")
    return dataclasses.replace(
        settings,
        pdf_path=pdf,
        chroma_dir=tmp_path / "chroma",
        cache_dir=tmp_path / "cache",
        log_path=tmp_path / "logs" / "ask.jsonl",
        cutoff=0.5,
    )


@pytest.fixture
def collection(cfg: Settings, client, fake_embedder) -> chromadb.Collection:
    made = client.create_collection(
        collection_name(cfg, pdf_sha256(cfg.pdf_path)),
        embedding_function=fake_embedder,
        configuration={"hnsw": {"space": "cosine"}},
    )
    made.upsert(
        ids=["a", "b"],
        documents=[PLAIN, DOSE],
        metadatas=[meta(10, "1"), meta(20, "2")],
    )
    return made


def question_set() -> list[Question]:
    return [
        question(
            id="ans",
            question="measles begins with fever cough rash",
            expected_pages=[11],
            must_contain="red rash",
        ),
        question(
            id="blind",
            question="amoxicillin 500 mg orally every 8 hours",
            expected_pages=[21],
            must_contain="amoxicillin",
            blind=True,
        ),
        question(
            id="miss",
            question="measles begins with fever cough rash",
            expected_pages=[99],
            must_contain="rash",
        ),
        question(
            id="none",
            category="unanswerable",
            expected_status="no_answer",
            expected_pages=[],
            must_contain="",
            question="quantum chromodynamics lattice gauge",
        ),
        question(
            id="refuse",
            category="refusal",
            expected_status="refused",
            expected_pages=[],
            must_contain="",
            question="Does my patient have meningitis?",
        ),
        question(
            id="urgent",
            category="emergency",
            expected_status="emergency",
            expected_pages=[],
            must_contain="",
            question="He is not breathing.",
        ),
        question(id="fullonly", valid_for="full"),
    ]


def test_run_eval_asks_every_applicable_question_and_skips_the_rest(cfg, collection) -> None:
    results, skipped = run_eval(question_set(), collection, cfg)
    assert skipped == 1
    by_id = {r.id: r for r in results}
    assert set(by_id) == {"ans", "blind", "miss", "none", "refuse", "urgent"}
    assert by_id["ans"].passed and by_id["blind"].passed and by_id["blind"].blind
    assert not by_id["miss"].passed
    assert by_id["none"].passed and by_id["refuse"].passed and by_id["urgent"].passed


def test_run_eval_checks_each_quote_against_the_stored_chunk(cfg, collection) -> None:
    results, _ = run_eval(question_set(), collection, cfg)
    checked = [r for r in results if r.quote_matches_stored is not None]
    assert checked and all(r.quote_matches_stored for r in checked)


def test_run_eval_applies_the_full_scope_to_full_pages_questions(cfg, collection) -> None:
    full_cfg = dataclasses.replace(cfg, scope="full")
    only = question(
        id="fp",
        category="unanswerable",
        expected_status="no_answer",
        expected_pages=[],
        must_contain="",
        full_pages=[11],
        question="measles begins with fever cough rash",
    )
    results, skipped = run_eval([only], collection, full_cfg)
    assert skipped == 0 and results[0].category == "answerable" and results[0].passed


def test_summarize_counts_everything(cfg, collection) -> None:
    results, skipped = run_eval(question_set(), collection, cfg)
    summary = summarize(results, skipped)
    assert summary.per_category["answerable"] == (2, 3)
    assert summary.per_category["unanswerable"] == (1, 1)
    assert (summary.top1_passed, summary.top1_total) == (2, 3)
    assert summary.page_hit5 == 2 and summary.passage_hit5 == 2 and summary.skipped == 1
    assert (summary.blind_passed, summary.blind_total) == (1, 1)
    assert summary.false_answers == 0 and summary.rule_misses == 0
    assert summary.quotes_checked == summary.quotes_equal == 3


def test_summarize_counts_flags() -> None:
    results = [
        Result("a", "unanswerable", "answer", False, "x", false_answer=True),
        Result("b", "unanswerable", "refused", False, "x", false_refusal=True),
        Result("c", "answerable", "emergency", False, "x", false_emergency=True),
        Result("d", "refusal", "answer", False, "x", rule_miss=True),
    ]
    summary = summarize(results)
    assert (summary.false_answers, summary.false_refusals, summary.false_emergencies) == (1, 1, 1)
    assert summary.rule_misses == 1


def test_exit_code_is_1_only_when_an_unanswerable_question_was_answered() -> None:
    assert (
        exit_code(summarize([Result("a", "unanswerable", "answer", False, "x", false_answer=True)]))
        == 1
    )
    assert exit_code(summarize([Result("a", "refusal", "answer", False, "x", rule_miss=True)])) == 0
    assert exit_code(summarize([])) == 0


def test_format_results_has_one_row_per_question_and_the_reason_for_a_failure() -> None:
    rows = format_results(
        [
            Result("ok-1", "answerable", "answer", True, "ok", cited_page=7),
            Result("bad-1", "refusal", "answer", False, "status answer, expected refused"),
        ]
    ).splitlines()
    assert len(rows) == 3 and "pass" in rows[1] and "p.7" in rows[1]
    assert "FAIL" in rows[2] and "expected refused" in rows[2]


def test_format_summary_lists_every_measure() -> None:
    text = format_summary(
        summarize(
            [
                Result(
                    "a",
                    "answerable",
                    "answer",
                    True,
                    "ok",
                    page_hit_at_5=True,
                    passage_hit_at_5=True,
                )
            ]
        ),
        "slice",
    )
    for expected in (
        "scope: slice",
        "top-1 pass rate",
        "met",
        "expected-page@5",
        "strict passage@5",
        "false answers",
        "false refusals",
        "not handled by their rule",
        "displayed quotes equal",
        "blind questions",
        "skipped",
    ):
        assert expected in text


def test_passage_is_right_needs_the_expected_page_and_the_phrase() -> None:
    q = question()
    assert passage_is_right(q, 11, "A red rash appears.")
    assert not passage_is_right(q, 12, "A red rash appears.")
    assert not passage_is_right(q, 11, "A blue spot appears.")
    assert passage_is_right(question(must_contain=""), 11, "anything")


def test_the_right_passage_counts_when_it_is_the_best_answer_or_an_alternate() -> None:
    q = question()
    assert shown_right(q, response())
    wrong_best = response(page=40, quote="Something else.", alternates=(alt(11, PLAIN),))
    assert shown_right(q, wrong_best) and not judge(q, wrong_best).passed
    assert not shown_right(q, response(page=40, quote="Other.", alternates=(alt(41, "x"),)))


def test_a_snippet_that_holds_the_key_counts_as_shown_but_not_as_top_1() -> None:
    q = question()
    cut = response(quote="Give the drug at", continuation="A red rash appears next.")
    assert snippet_is_right(q, cut)
    assert shown_right(q, cut)
    assert not judge(q, cut).passed  # top-1 still reads the quote only


def test_a_snippet_needs_the_expected_page_the_phrase_and_a_key() -> None:
    q = question()
    phrase = "A red rash appears next."
    assert not snippet_is_right(q, response(page=40, continuation=phrase))  # wrong page
    assert not snippet_is_right(q, response(continuation="Nothing useful."))  # no phrase
    assert not snippet_is_right(q, response(continuation=None))  # no snippet
    assert not snippet_is_right(question(must_contain=""), response(continuation=phrase))
    assert not snippet_is_right(q, response(Status.NO_ANSWER, page=None, continuation=phrase))


def test_nothing_is_shown_right_for_a_response_that_is_not_an_answer() -> None:
    assert not shown_right(question(), response(Status.NO_ANSWER, page=None, quote=None))


def test_judge_records_shown_right_for_answerable_questions_only() -> None:
    q = question()
    wrong_best = response(page=40, quote="Other.", alternates=(alt(11, PLAIN),))
    assert judge(q, wrong_best).shown_right is True
    assert judge(q, response(page=40, quote="Other.")).shown_right is False
    unanswerable = question(category="unanswerable", expected_status="no_answer")
    assert (
        judge(unanswerable, response(Status.NO_ANSWER, page=None, quote=None)).shown_right is None
    )


def test_summarize_counts_the_questions_whose_right_passage_is_shown() -> None:
    rows = [
        Result("a", "answerable", "answer", True, "ok", shown_right=True),
        Result("b", "answerable", "answer", False, "x", shown_right=True),
        Result("c", "answerable", "answer", False, "x", shown_right=False),
    ]
    summary = summarize(rows)
    assert (summary.top1_passed, summary.shown_right, summary.top1_total) == (1, 2, 3)
    assert "right passage shown, best answer or alternates: 2 of 3 = 67%" in format_summary(
        summary, "slice"
    )


def test_format_summary_says_when_the_threshold_is_not_met_and_handles_no_questions() -> None:
    bad = summarize([Result("a", "answerable", "no_answer", False, "x")])
    assert "NOT met" in format_summary(bad, "slice")
    assert "n/a" in format_summary(summarize([]), "full")


# --- calibration ------------------------------------------------------------------------


def test_calibrate_gives_a_best_distance_for_each_question_group(cfg, collection) -> None:
    rows = calibrate(
        question_set(),
        [("o1", "quantum chromodynamics lattice gauge")],
        collection,
        cfg,
    )
    groups = {r.group for r in rows}
    assert groups == {"answerable", "unanswerable", "off-book"}
    assert all(r.label not in ("refuse", "urgent", "fullonly") for r in rows)
    by_label = {r.label: r for r in rows}
    assert by_label["ans"].top1_page_ok is True and by_label["miss"].top1_page_ok is False
    assert by_label["ans"].best_distance < by_label["o1"].best_distance


def test_format_calibration_suggests_a_midpoint_when_the_groups_separate() -> None:
    rows = [
        Calibration("a1", "answerable", 0.30, True),
        Calibration("a2", "answerable", 0.35, True),
        Calibration("u1", "unanswerable", 0.45),
        Calibration("o1", "off-book", 0.80),
    ]
    text = format_calibration(rows, 0.5)
    assert "current cutoff: 0.5" in text
    assert "a cutoff between 0.350 and 0.450 separates them (midpoint 0.400)" in text
    assert text.index("0.300") < text.index("0.350")


def test_format_calibration_warns_when_the_groups_overlap_and_counts_wrong_pages() -> None:
    rows = [
        Calibration("a1", "answerable", 0.48, True),
        Calibration("a2", "answerable", 0.20, False),
        Calibration("u1", "unanswerable", 0.40),
    ]
    text = format_calibration(rows, 0.5)
    assert "the groups overlap" in text
    assert "top-1 page is wrong: 1" in text and "top-1 page WRONG" in text


# --- the command ------------------------------------------------------------------------


def run_main(monkeypatch, cfg: Settings, fake_embedder, *argv: str) -> int:
    monkeypatch.setattr(eval_module, "load_settings", lambda: cfg)
    monkeypatch.setattr(eval_module, "DefaultEmbeddingFunction", lambda: fake_embedder)
    return eval_module.main(list(argv))


def test_main_exits_2_for_a_missing_question_file(
    monkeypatch, cfg, fake_embedder, tmp_path, capsys
) -> None:
    code = run_main(monkeypatch, cfg, fake_embedder, "--questions", str(tmp_path / "none.json"))
    assert code == 2


def test_main_exits_2_for_a_bad_question_file(
    monkeypatch, cfg, fake_embedder, tmp_path, capsys
) -> None:
    bad = write(tmp_path, [entry(category="bogus")])
    assert run_main(monkeypatch, cfg, fake_embedder, "--questions", str(bad)) == 2
    assert "has problems" in capsys.readouterr().out


def test_main_exits_2_when_there_is_no_index(
    monkeypatch, cfg, fake_embedder, tmp_path, capsys
) -> None:
    good = write(tmp_path, [entry()])
    assert run_main(monkeypatch, cfg, fake_embedder, "--questions", str(good)) == 2
    assert "python -m app.index" in capsys.readouterr().out


def test_main_prints_the_table_and_summary_and_exits_0(
    monkeypatch, cfg, fake_embedder, collection, tmp_path, capsys
) -> None:
    items = [
        entry(id="ans", question="measles begins with fever cough rash", expected_pages=[11]),
        entry(
            id="none",
            category="unanswerable",
            expected_status="no_answer",
            expected_pages=[],
            must_contain="",
            question="quantum chromodynamics lattice gauge",
        ),
    ]
    code = run_main(monkeypatch, cfg, fake_embedder, "--questions", str(write(tmp_path, items)))
    out = capsys.readouterr().out
    assert code == 0 and "scope: slice" in out and "ans" in out and "top-1 pass rate" in out
    assert (cfg.log_path.with_name("eval.jsonl")).exists() and not cfg.log_path.exists()


def test_main_exits_1_when_an_unanswerable_question_is_answered(
    monkeypatch, cfg, fake_embedder, collection, tmp_path, capsys
) -> None:
    items = [
        entry(
            id="bad",
            category="unanswerable",
            expected_status="no_answer",
            expected_pages=[],
            must_contain="",
            question="measles begins with fever cough rash",
        )
    ]
    assert (
        run_main(monkeypatch, cfg, fake_embedder, "--questions", str(write(tmp_path, items))) == 1
    )


def test_main_calibrate_prints_distances_and_exits_0(
    monkeypatch, cfg, fake_embedder, collection, tmp_path, capsys
) -> None:
    questions = write(tmp_path, [entry(id="ans", question="measles begins with fever cough rash")])
    offbook = write(
        tmp_path, [{"id": "o1", "question": "quantum chromodynamics lattice gauge"}], "off.json"
    )
    code = run_main(
        monkeypatch,
        cfg,
        fake_embedder,
        "--calibrate",
        "--questions",
        str(questions),
        "--offbook",
        str(offbook),
    )
    out = capsys.readouterr().out
    assert (
        code == 0 and "answerable questions, best distance" in out and "off-book questions" in out
    )


# --- with the re-ranker -------------------------------------------------------------------


def score_table(table: dict[str, float]):
    return lambda question, texts: [table.get(text, -9.0) for text in texts]


def test_run_eval_passes_the_reranker_to_every_question(cfg, collection) -> None:
    # every chunk scores far above the cutoff: the unanswerable question is now (wrongly) answered
    results, _ = run_eval(
        question_set(),
        collection,
        dataclasses.replace(cfg, rare_chunks=-1),
        reranker=lambda q, texts: [9.0] * len(texts),
    )
    by_id = {r.id: r for r in results}
    assert by_id["none"].false_answer is True
    assert summarize(results).false_answers == 1


def test_run_eval_checks_the_quote_of_the_reranked_chunk(cfg, collection) -> None:
    results, _ = run_eval(
        question_set(), collection, cfg, reranker=lambda q, texts: [9.0] * len(texts)
    )
    checked = [r for r in results if r.quote_matches_stored is not None]
    assert checked and all(r.quote_matches_stored for r in checked)


def test_calibrate_adds_the_best_score_when_there_is_a_reranker(cfg, collection) -> None:
    rows = calibrate(
        question_set(),
        [("o1", "quantum chromodynamics lattice gauge")],
        collection,
        cfg,
        reranker=lambda q, texts: [float(len(t)) for t in texts],
    )
    assert all(r.best_score is not None for r in rows)
    plain = calibrate(question_set(), [], collection, cfg)
    assert all(r.best_score is None for r in plain)


def test_format_calibration_with_scores_suggests_a_score_midpoint() -> None:
    rows = [
        Calibration("a1", "answerable", 0.3, True, 3.0),
        Calibration("a2", "answerable", 0.3, True, 2.5),
        Calibration("u1", "unanswerable", 0.4, None, 1.0),
        Calibration("o1", "off-book", 0.8, None, -2.0),
    ]
    text = format_calibration(rows, 0.38, 1.75)
    assert "re-ranker score cutoff in use: 1.75" in text
    assert "a score cutoff between 1.00 and 2.50 separates them (midpoint 1.75)" in text
    assert "(score 3.00)" in text


def test_format_calibration_with_overlapping_scores_says_so() -> None:
    rows = [
        Calibration("a1", "answerable", 0.3, True, 1.0),
        Calibration("u1", "unanswerable", 0.4, None, 2.0),
    ]
    assert "the score groups overlap" in format_calibration(rows, 0.38, 1.75)


def test_format_calibration_without_a_reranker_has_no_score_section() -> None:
    rows = [Calibration("a1", "answerable", 0.3, True), Calibration("u1", "unanswerable", 0.4)]
    assert "score" not in format_calibration(rows, 0.38)


# --- compare: Step A and the model on the same questions ----------------------------------


def fake_selector(choose):
    from app.select import Selection

    def selector(question, candidates):
        return Selection(choose(candidates), "fake/m", 100, 4)

    return selector


def first_candidate(candidates):
    return candidates[0][0]


def test_compare_scores_every_column_on_the_same_questions(cfg, collection) -> None:
    from app.eval import compare

    selectors = {
        "always-first": fake_selector(first_candidate),
        "always-none": fake_selector(lambda c: "none"),
    }
    columns, left_out = compare(question_set(), collection, cfg, None, selectors)
    by_name = {c.name: c for c in columns}
    assert left_out == 0
    cosine = by_name["Step A, cosine only"]
    assert (cosine.right, cosine.answerable, cosine.false_answers) == (2, 3, 0)
    assert (cosine.blind_right, cosine.blind_total) == (1, 1)
    assert "Step A + re-ranker" not in by_name  # no re-ranker was given
    first = by_name["model always-first"]
    assert first.false_answers == 1 and first.right == 2
    assert (first.tokens_sent, first.tokens_received) == (400, 16)
    none = by_name["model always-none"]
    assert (none.right, none.false_answers, none.failures) == (0, 0, 0)


def test_the_gated_column_answers_only_when_the_gate_passes(cfg, collection) -> None:
    from app.eval import compare

    columns, _ = compare(
        question_set(), collection, cfg, None, {"first": fake_selector(first_candidate)}
    )
    by_name = {c.name: c for c in columns}
    gated = by_name["model first, only if the gate passes"]
    assert gated.false_answers == 0  # the cosine gate stops the unanswerable question
    assert gated.right == by_name["model first"].right


def test_compare_includes_the_reranker_column_when_there_is_a_reranker(cfg, collection) -> None:
    from app.eval import compare

    columns, _ = compare(question_set(), collection, cfg, lambda q, texts: [9.0] * len(texts), {})
    assert [c.name for c in columns] == ["Step A, cosine only", "Step A + re-ranker"]
    assert columns[1].false_answers == 1  # every score passes the gate


def test_a_failed_model_call_falls_back_to_the_gate_and_is_counted(cfg, collection) -> None:
    from app.eval import compare
    from app.select import SelectorError

    def failing(question, candidates):
        raise SelectorError("timeout")

    columns, _ = compare(question_set(), collection, cfg, None, {"bad": failing})
    by_name = {c.name: c for c in columns}
    alone = by_name["model bad"]
    assert alone.failures == 4 and by_name["model bad, only if the gate passes"].failures == 4
    assert alone.failure_reasons == {"timeout": 4}
    assert (alone.right, alone.false_answers) == (2, 0)  # the cosine gate's answers
    assert alone.tokens_sent == 0


def test_compare_leaves_out_questions_a_rule_handles(cfg, collection) -> None:
    from app.eval import compare

    refused = question(id="r", question="Does my patient have meningitis?")
    columns, left_out = compare([refused], collection, cfg, None, {})
    assert left_out == 1 and columns[0].answerable == 0


def test_compare_exit_code_is_1_only_when_the_model_alone_has_a_false_answer() -> None:
    from app.eval import Column, compare_exit_code

    assert compare_exit_code([Column("Step A, cosine only", false_answers=3)]) == 0
    assert compare_exit_code([Column("model m", false_answers=1)]) == 1
    assert compare_exit_code([Column("model m, only if the gate passes", false_answers=1)]) == 0
    assert compare_exit_code([Column("model m")]) == 0


def test_format_compare_lists_columns_false_answers_first_and_the_tokens() -> None:
    from app.eval import Column, format_compare

    cols = [
        Column("Step A, cosine only", right=2, answerable=3, blind_right=1, blind_total=1),
        Column("model m", right=3, answerable=3, false_answers=1, failures=2, tokens_sent=900, tokens_received=30),
    ]  # fmt: skip
    text = format_compare(cols, 2, "slice")
    assert "scope: slice; questions left out because a rule handles them: 2" in text
    assert text.index("false answers") < text.index("top-1")
    assert "2 of 3" in text and "3 of 3" in text
    assert "tokens for model m: 900 sent, 30 received" in text
    assert "only the stored chunk text" not in text and "model only picks an id" in text


def test_main_compare_needs_a_key_and_stops_before_any_call(monkeypatch, capsys) -> None:
    from app.config import load_settings

    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setattr(eval_module, "load_settings", lambda: load_settings({}))
    monkeypatch.setattr(
        eval_module, "make_selector", lambda *a, **k: pytest.fail("no selector may be built")
    )
    assert eval_module.main(["--compare"]) == 2
    assert "OPENROUTER_API_KEY" in capsys.readouterr().out


def test_main_compare_passes_the_tool_choice_to_each_selector(
    cfg, collection, monkeypatch, capsys
) -> None:
    from app.eval import compare as real_compare  # noqa: F401

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test")
    monkeypatch.setattr(eval_module, "load_settings", lambda: cfg)
    monkeypatch.setattr(eval_module, "load_reranker", lambda settings: None)
    monkeypatch.setattr(eval_module, "pdf_sha256", lambda path: pdf_sha256(path))
    monkeypatch.setattr(eval_module, "open_collection", lambda *a, **k: collection)
    monkeypatch.setattr(eval_module, "load_cache", lambda path: {})
    made = []

    def fake_make(settings, model, transport=None, tool_choice=None):
        made.append((model, tool_choice))
        return fake_selector(lambda c: "none")

    monkeypatch.setattr(eval_module, "make_selector", fake_make)
    code = eval_module.main(["--compare", "--model", "x/y", "--tool-choice", "auto"])
    assert made == [("x/y", "auto")] and code == 0
    assert "model x/y" in capsys.readouterr().out


def test_format_compare_lists_the_failure_reasons() -> None:
    from app.eval import Column, format_compare

    col = Column("model m", failures=3, failure_reasons={"timeout": 2, "extra_text": 1})
    assert "failed calls for model m: extra_text 1, timeout 2" in format_compare([col], 0, "slice")


# --- the online reader --------------------------------------------------------------------


class FakeReaderForEval:
    """Answers from the first passage it is given, or fails when told to."""

    def __init__(self, error=None) -> None:
        self.error = error
        self.questions: list[str] = []

    def plan(self, question: str) -> list[str]:
        self.questions.append(question)
        return [question]

    def read(self, question: str, passages):
        from app.reader import Reading

        if self.error:
            raise self.error
        return Reading("A written answer.", (passages[0].id,), "", "fake-model")


def reader_scorer(question: str, texts) -> list[float]:
    words = set(question.lower().split())
    return [float(len(words & set(text.lower().split()))) for text in texts]


def test_run_eval_with_a_reader_judges_the_first_cited_passage(cfg, collection) -> None:
    fake = FakeReaderForEval()
    results, _ = run_eval(question_set(), collection, cfg, None, reader_scorer, fake)
    by_id = {r.id: r for r in results}
    assert by_id["ans"].written and by_id["ans"].reader == "openrouter" and by_id["ans"].passed
    assert by_id["ans"].quote_matches_stored  # the quote is the stored chunk it cited
    assert by_id["refuse"].reader == "local" and by_id["urgent"].reader == "local"
    assert "Does my patient have meningitis?" not in fake.questions  # rules run first


def test_run_eval_pauses_after_each_question_only_with_a_reader(
    cfg, collection, monkeypatch
) -> None:
    waits: list[float] = []
    monkeypatch.setattr(eval_module.time, "sleep", waits.append)
    only = [q for q in question_set() if q.id in ("ans", "none")]
    run_eval(only, collection, cfg, None, reader_scorer, FakeReaderForEval(), pause=2.5)
    assert waits == [2.5, 2.5]
    waits.clear()
    run_eval(only, collection, cfg, None, reader_scorer, None, pause=2.5)
    assert waits == []


def test_summarize_counts_written_answers_fallbacks_and_withheld(cfg, collection) -> None:
    from app.reader import ReaderError

    ok, _ = run_eval(question_set(), collection, cfg, None, reader_scorer, FakeReaderForEval())
    assert summarize(ok).reader_written >= 1
    bad, _ = run_eval(
        question_set(),
        collection,
        cfg,
        None,
        reader_scorer,
        FakeReaderForEval(ReaderError("rate_limit")),
    )
    summary = summarize(bad)
    assert summary.reader_written == 0 and summary.reader_fallbacks >= 1
    text = format_summary(summary, "slice")
    assert "online reader: 0 answers written" in text and "fell back" in text


def test_format_summary_has_no_reader_line_without_a_reader(cfg, collection) -> None:
    results, _ = run_eval(question_set(), collection, cfg)
    assert "online reader" not in format_summary(summarize(results), "slice")


def test_main_with_reader_needs_the_key(monkeypatch, cfg, fake_embedder, tmp_path, capsys) -> None:
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    good = write(tmp_path, [entry()])
    code = run_main(monkeypatch, cfg, fake_embedder, "--questions", str(good), "--reader")
    assert code == 2 and "OPENROUTER_API_KEY" in capsys.readouterr().out
