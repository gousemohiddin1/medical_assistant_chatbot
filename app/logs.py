"""A summary of the request log. Run: python -m app.logs [--eval] [--file PATH]

Reads the JSON lines that `ask()` writes (data/logs/ask.jsonl, or eval.jsonl with --eval) and
prints how many questions ended in each status, which rules fired, which gate and selector were
used, how long requests took (median, 95th percentile, longest) and the model tokens. The log
never holds question text, so neither does this report. Exit codes: 0 done, 2 no log to read.
"""

import argparse
import collections
import json
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from app.config import Settings, load_settings

STAGES = ("total", "search", "rewrite", "rerank", "select")


@dataclass
class LogSummary:
    records: int = 0
    skipped_lines: int = 0  # lines that were not valid JSON objects
    first_time: str | None = None
    last_time: str | None = None
    statuses: collections.Counter = field(default_factory=collections.Counter)
    rules: collections.Counter = field(default_factory=collections.Counter)
    gates: collections.Counter = field(default_factory=collections.Counter)
    selectors: collections.Counter = field(default_factory=collections.Counter)
    selector_errors: collections.Counter = field(default_factory=collections.Counter)
    timings: dict[str, list[float]] = field(default_factory=lambda: {s: [] for s in STAGES})
    tokens_sent: int = 0
    tokens_received: int = 0


def read_records(path: Path) -> tuple[list[dict], int]:
    """The records in a log file and the number of lines that could not be read."""
    records: list[dict] = []
    skipped = 0
    with Path(path).open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except ValueError:
                skipped += 1
                continue
            if isinstance(record, dict):
                records.append(record)
            else:
                skipped += 1
    return records, skipped


def percentile(values: Sequence[float], share: float) -> float:
    """The nearest-rank percentile (`share` between 0 and 1) of a non-empty list."""
    ordered = sorted(values)
    rank = max(1, math.ceil(share * len(ordered)))
    return ordered[rank - 1]


def summarize(records: Iterable[Mapping], skipped: int = 0) -> LogSummary:
    summary = LogSummary(skipped_lines=skipped)
    for record in records:
        summary.records += 1
        when = record.get("time")
        if isinstance(when, str):
            summary.first_time = min(filter(None, [summary.first_time, when]))
            summary.last_time = max(filter(None, [summary.last_time, when]))
        summary.statuses[str(record.get("status", "unknown"))] += 1
        if record.get("rule_name"):
            summary.rules[str(record["rule_name"])] += 1
        if record.get("gate"):
            summary.gates[str(record["gate"])] += 1
        if record.get("selector"):
            summary.selectors[str(record["selector"])] += 1
        if record.get("selector_error"):
            summary.selector_errors[str(record["selector_error"])] += 1
        timing = record.get("timing_ms")
        if isinstance(timing, dict):
            for stage in STAGES:
                if isinstance(timing.get(stage), int | float):
                    summary.timings[stage].append(float(timing[stage]))
        for key, attribute in (
            ("tokens_sent", "tokens_sent"),
            ("tokens_received", "tokens_received"),
        ):
            if isinstance(record.get(key), int):
                setattr(summary, attribute, getattr(summary, attribute) + record[key])
    return summary


def counts_line(counter: collections.Counter, total: int) -> str:
    return ", ".join(
        f"{name} {count} ({count / total:.0%})" for name, count in counter.most_common()
    )


def format_summary(summary: LogSummary, source: str = "") -> str:
    if not summary.records:
        return f"{source}: no records".strip(": ")
    lines = [f"log: {source}" if source else "log"]
    lines.append(f"requests: {summary.records} ({summary.first_time} to {summary.last_time})")
    if summary.skipped_lines:
        lines.append(f"lines skipped (not valid records): {summary.skipped_lines}")
    lines.append(f"status: {counts_line(summary.statuses, summary.records)}")
    if summary.rules:
        lines.append(f"rules that fired: {counts_line(summary.rules, sum(summary.rules.values()))}")
    if summary.gates:
        lines.append(f"gate: {counts_line(summary.gates, sum(summary.gates.values()))}")
    if summary.selectors:
        lines.append(f"selector: {counts_line(summary.selectors, sum(summary.selectors.values()))}")
    if summary.selector_errors:
        errors = ", ".join(f"{k} {v}" for k, v in summary.selector_errors.most_common())
        lines.append(f"selector failures by reason: {errors}")
    if any(summary.timings.values()):
        lines.append("time in ms (median / 95th percentile / longest):")
        for stage in STAGES:
            values = summary.timings[stage]
            if values:
                lines.append(
                    f"  {stage:<7} n={len(values):<5} {percentile(values, 0.5):>8.1f} "
                    f"{percentile(values, 0.95):>8.1f} {max(values):>8.1f}"
                )
    else:
        lines.append("time: no timings in this log (written before timing was added)")
    if summary.tokens_sent or summary.tokens_received:
        lines.append(
            f"model tokens: {summary.tokens_sent} sent, {summary.tokens_received} received"
        )
    return "\n".join(lines)


def log_file(settings: Settings, use_eval: bool) -> Path:
    return settings.log_path.with_name("eval.jsonl") if use_eval else settings.log_path


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Summarize the request log.")
    parser.add_argument("--eval", action="store_true", help="read eval.jsonl instead of ask.jsonl")
    parser.add_argument("--file", type=Path, help="read this log file")
    args = parser.parse_args(argv)
    path = args.file or log_file(load_settings(), args.eval)
    try:
        records, skipped = read_records(path)
    except OSError:
        print(f"No log to read at {path}. Ask a question first.")
        return 2
    print(format_summary(summarize(records, skipped), str(path)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
