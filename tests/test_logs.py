import json
from pathlib import Path

import pytest

from app import logs
from app.logs import (
    LogSummary,
    format_summary,
    log_file,
    main,
    percentile,
    read_records,
    summarize,
)


def record(**changes) -> dict:
    base = {
        "time": "2026-11-26T10:00:00+00:00",
        "request_id": "r1",
        "status": "answer",
        "rule_name": None,
        "gate": "rerank",
        "selector": "local",
        "timing_ms": {"total": 50.0, "search": 30.0, "rewrite": 2.0, "rerank": 15.0},
    }
    base.update(changes)
    return base


def write(path: Path, lines: list[str]) -> Path:
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


# --- reading ------------------------------------------------------------------------------


def test_read_records_returns_the_objects_and_counts_the_bad_lines(tmp_path) -> None:
    path = write(
        tmp_path / "a.jsonl",
        [json.dumps(record()), "", "{not json", "[1, 2]", json.dumps(record())],
    )
    records, skipped = read_records(path)
    assert len(records) == 2 and skipped == 2


def test_read_records_of_a_missing_file_raises_oserror(tmp_path) -> None:
    with pytest.raises(OSError):
        read_records(tmp_path / "none.jsonl")


# --- percentile ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("values", "share", "expected"),
    [([5.0], 0.5, 5.0), ([1.0, 2.0, 3.0, 4.0], 0.5, 2.0), ([1.0, 2.0, 3.0, 4.0], 0.95, 4.0),
     (list(map(float, range(1, 101))), 0.95, 95.0), ([9.0, 1.0, 5.0], 0.5, 5.0)],
)  # fmt: skip
def test_percentile_is_nearest_rank(values, share, expected) -> None:
    assert percentile(values, share) == expected


# --- summarizing --------------------------------------------------------------------------


def test_summarize_counts_statuses_rules_gates_and_selectors() -> None:
    records = [
        record(),
        record(status="no_answer", gate="cosine"),
        record(status="refused", rule_name="r1_symptom_diagnosis", gate=None, timing_ms={"total": 2.0}),
        record(selector="llm_failed", selector_error="timeout"),
        record(selector="llm", tokens_sent=100, tokens_received=5),
    ]  # fmt: skip
    summary = summarize(records)
    assert summary.records == 5
    assert summary.statuses == {"answer": 3, "no_answer": 1, "refused": 1}
    assert summary.rules == {"r1_symptom_diagnosis": 1}
    assert summary.gates == {"rerank": 3, "cosine": 1}
    assert summary.selectors == {"local": 3, "llm_failed": 1, "llm": 1}
    assert summary.selector_errors == {"timeout": 1}
    assert (summary.tokens_sent, summary.tokens_received) == (100, 5)


def test_summarize_collects_timings_per_stage_and_skips_missing_ones() -> None:
    summary = summarize([record(), record(timing_ms={"total": 2.0}), record(timing_ms=None)])
    assert summary.timings["total"] == [50.0, 2.0]
    assert summary.timings["search"] == [30.0] and summary.timings["select"] == []
    assert summary.timings["rewrite"] == [2.0]


def test_summarize_ignores_a_bad_timing_value() -> None:
    summary = summarize([record(timing_ms={"total": "slow", "search": None})])
    assert summary.timings["total"] == [] and summary.timings["search"] == []


def test_summarize_tracks_the_time_range() -> None:
    summary = summarize(
        [record(time="2026-11-26T12:00:00+00:00"), record(time="2026-11-25T08:00:00+00:00")]
    )
    assert summary.first_time == "2026-11-25T08:00:00+00:00"
    assert summary.last_time == "2026-11-26T12:00:00+00:00"


def test_summarize_of_nothing_is_an_empty_summary() -> None:
    summary = summarize([], skipped=3)
    assert isinstance(summary, LogSummary) and summary.records == 0 and summary.skipped_lines == 3


def test_a_record_with_no_status_counts_as_unknown() -> None:
    assert summarize([{"time": "t"}]).statuses == {"unknown": 1}


# --- the report ---------------------------------------------------------------------------


def test_format_summary_lists_the_counts_percentages_and_latency() -> None:
    records = [
        record(),
        record(status="no_answer"),
        record(status="refused", rule_name="e1_first_person_crisis"),
    ]
    text = format_summary(summarize(records, skipped=1), "ask.jsonl")
    assert "log: ask.jsonl" in text and "requests: 3" in text
    assert "answer 1 (33%)" in text and "no_answer 1 (33%)" in text
    assert "lines skipped (not valid records): 1" in text
    assert "rules that fired: e1_first_person_crisis 1 (100%)" in text
    assert "total   n=3" in text and "search  n=3" in text
    assert "select" not in text.split("time in ms")[1]  # a stage that never ran is not listed


def test_format_summary_shows_selector_failures_and_tokens() -> None:
    records = [
        record(
            selector="llm_failed", selector_error="no_tool_call", tokens_sent=7, tokens_received=1
        )
    ]
    text = format_summary(summarize(records))
    assert "selector failures by reason: no_tool_call 1" in text
    assert "model tokens: 7 sent, 1 received" in text


def test_format_summary_says_when_a_log_has_no_timings() -> None:
    text = format_summary(summarize([record(timing_ms=None)]))
    assert "no timings in this log" in text


def test_format_summary_of_an_empty_log() -> None:
    assert format_summary(summarize([]), "x.jsonl") == "x.jsonl: no records"


def test_the_report_has_no_question_text_even_if_a_record_had_one() -> None:
    text = format_summary(summarize([record(question="Does my patient have measles?")]))
    assert "measles" not in text


# --- the command --------------------------------------------------------------------------


def test_log_file_picks_the_ask_or_the_eval_log(settings) -> None:
    assert log_file(settings, False).name == "ask.jsonl"
    assert log_file(settings, True).name == "eval.jsonl"
    assert log_file(settings, True).parent == settings.log_path.parent


def test_main_prints_the_summary_of_a_file(tmp_path, capsys) -> None:
    path = write(tmp_path / "x.jsonl", [json.dumps(record())])
    assert main(["--file", str(path)]) == 0
    assert "requests: 1" in capsys.readouterr().out


def test_main_without_a_log_exits_2_with_a_hint(tmp_path, capsys) -> None:
    assert main(["--file", str(tmp_path / "none.jsonl")]) == 2
    assert "No log to read" in capsys.readouterr().out


def test_main_reads_the_eval_log_with_the_eval_flag(
    settings, tmp_path, monkeypatch, capsys
) -> None:
    import dataclasses

    cfg = dataclasses.replace(settings, log_path=tmp_path / "ask.jsonl")
    write(tmp_path / "eval.jsonl", [json.dumps(record(status="no_answer"))])
    monkeypatch.setattr(logs, "load_settings", lambda: cfg)
    assert main(["--eval"]) == 0
    assert "no_answer 1" in capsys.readouterr().out
    assert main([]) == 2  # no ask.jsonl there
