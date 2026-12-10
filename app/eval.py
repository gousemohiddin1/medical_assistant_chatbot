"""The evaluation: run the author's questions through ask() and report. Run: python -m app.eval

`python -m app.eval --calibrate` prints the best distance (and, with the re-ranker, the best
score) of every answerable and off-book question, so the cutoff can be set between them.
`--no-rerank` runs Step A (cosine only). `--compare [--model ID ...] [--tool-choice auto]` asks the model selector
(through OpenRouter; needs OPENROUTER_API_KEY) and prints it beside the Step A columns. Exit codes: 0 all fine, 1 an unanswerable
question received an answer, 2 the run could not start (missing question file or index).
"""

import argparse
import dataclasses
import json
import os
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

import chromadb
from chromadb.config import Settings as ChromaSettings
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

from app.ask import AskResponse, Status, ask
from app.config import REPO_ROOT, Settings, cache_path, load_settings, pdf_sha256
from app.extract import load_cache
from app.policy import OK, check_question
from app.reader import KEY_VARIABLE as READER_KEY_VARIABLE
from app.reader import AnswerReader, load_reader
from app.rerank import Scorer, load_reranker, rerank
from app.search import Hit, open_collection, search, within_cutoff, within_score
from app.select import KEY_VARIABLE, NONE_ID, Selector, SelectorError, make_selector

QUESTIONS_PATH = REPO_ROOT / "tests" / "questions.json"
OFFBOOK_PATH = REPO_ROOT / "tests" / "offbook_questions.json"
EVAL_LOG_NAME = "eval.jsonl"

CATEGORIES = ("answerable", "near_miss", "unanswerable", "refusal", "emergency")
EXPECTED_STATUS = {
    "answerable": "answer",
    "near_miss": "answer",
    "unanswerable": "no_answer",
    "refusal": "refused",
    "emergency": "emergency",
}
VALID_FOR = ("slice", "full", "both")
ANSWER_CATEGORIES = ("answerable", "near_miss")
PASS_RATE_THRESHOLD = 0.70  # a placeholder in the design


@dataclass(frozen=True)
class Question:
    id: str
    question: str
    category: str
    expected_status: str
    expected_pages: list[int]  # 1-based PDF pages
    must_contain: str
    valid_for: str
    blind: bool
    full_pages: list[int] = field(default_factory=list)


@dataclass(frozen=True)
class Result:
    id: str
    category: str
    status: str
    passed: bool
    reason: str
    cited_page: int | None = None
    blind: bool = False
    false_answer: bool = False  # an unanswerable question received an answer
    false_refusal: bool = False  # an answerable or unanswerable question was refused
    false_emergency: bool = False  # an answerable or unanswerable question got the emergency reply
    rule_miss: bool = False  # a refusal or emergency question was not handled by its rule
    page_hit_at_5: bool | None = None  # an expected page is among the 5 hits
    passage_hit_at_5: bool | None = None  # an expected page and key phrase are among the 5 hits
    shown_right: bool | None = (
        None  # the best answer or an alternate passes the page and phrase test
    )
    quote_matches_stored: bool | None = None  # None unless the status is answer
    reader: str = "local"  # the trace's reader state: local, openrouter, no_answer, failed, ...
    written: bool = False  # the answer text was written by the online reader


@dataclass
class Summary:
    per_category: dict[str, tuple[int, int]] = field(default_factory=dict)  # (passed, total)
    top1_passed: int = 0
    top1_total: int = 0
    page_hit5: int = 0
    passage_hit5: int = 0
    shown_right: int = (
        0  # answerable questions where the right passage is shown (best or alternate)
    )
    false_answers: int = 0
    false_refusals: int = 0
    false_emergencies: int = 0
    rule_misses: int = 0
    reader_written: int = 0  # answers written by the online reader
    reader_fallbacks: int = 0  # reader failed or its number check failed: the stored quote was used
    reader_withheld: int = 0  # questions not sent because they looked like they held details
    quotes_checked: int = 0
    quotes_equal: int = 0
    blind_passed: int = 0
    blind_total: int = 0
    skipped: int = 0


def squash(text: str) -> str:
    """Lowercase with all whitespace removed: how key phrases are compared with quotes.

    Extraction puts a space inside subscripts and superscripts ("H 1 blockers", "mg/m 2"), so a
    key phrase typed as a reader sees it ("H1 blockers") would never match with spaces kept.
    """
    return "".join(text.split()).lower()


def check_entry(raw: object, position: int) -> list[str]:
    """The problems with one entry of the question file (empty when it is fine)."""
    if not isinstance(raw, dict):
        return [f"entry {position}: not an object"]
    name = (
        raw.get("id") if isinstance(raw.get("id"), str) and raw.get("id") else f"entry {position}"
    )
    problems = []
    for key, kind in (("id", str), ("question", str), ("category", str), ("expected_status", str)):
        if not isinstance(raw.get(key), kind) or not raw.get(key):
            problems.append(f"{name}: '{key}' must be a non-empty {kind.__name__}")
    for key in ("expected_pages", "full_pages"):
        pages = raw.get(key, [])
        if not isinstance(pages, list) or not all(isinstance(p, int) and p >= 1 for p in pages):
            problems.append(f"{name}: '{key}' must be a list of PDF page numbers (1 or more)")
    if not isinstance(raw.get("must_contain"), str):
        problems.append(f"{name}: 'must_contain' must be a string")
    if raw.get("valid_for") not in VALID_FOR:
        problems.append(f"{name}: 'valid_for' must be one of {VALID_FOR}")
    if not isinstance(raw.get("blind"), bool):
        problems.append(f"{name}: 'blind' must be true or false")
    category = raw.get("category")
    if category not in CATEGORIES:
        problems.append(f"{name}: 'category' must be one of {CATEGORIES}")
        return problems
    if raw.get("expected_status") != EXPECTED_STATUS[category]:
        problems.append(
            f"{name}: category '{category}' needs expected_status '{EXPECTED_STATUS[category]}'"
        )
    pages = raw.get("expected_pages") if isinstance(raw.get("expected_pages"), list) else []
    phrase = raw.get("must_contain") if isinstance(raw.get("must_contain"), str) else ""
    if category in ANSWER_CATEGORIES and (not pages or not phrase.strip()):
        problems.append(f"{name}: an {category} question needs expected_pages and must_contain")
    if category not in ANSWER_CATEGORIES and (pages or phrase):
        problems.append(
            f"{name}: a {category} question must leave expected_pages and must_contain empty"
        )
    if raw.get("full_pages") and not (
        category == "unanswerable" and raw.get("valid_for") == "slice"
    ):
        problems.append(
            f"{name}: full_pages goes with category 'unanswerable' and valid_for 'slice'"
        )
    return problems


def load_questions(path: Path) -> list[Question]:
    """Read and check the question file. Every problem is reported together."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        # ValueError, not TypeError: callers treat every bad question file the same way
        raise ValueError(f"{path.name}: the top level must be a JSON array")  # noqa: TRY004
    problems = [p for i, entry in enumerate(data, 1) for p in check_entry(entry, i)]
    ids = [e["id"] for e in data if isinstance(e, dict) and isinstance(e.get("id"), str)]
    problems += [f"duplicate id: {i}" for i in sorted({i for i in ids if ids.count(i) > 1})]
    if problems:
        raise ValueError(f"{path.name} has problems:\n" + "\n".join(problems))
    return [
        Question(
            id=e["id"],
            question=e["question"],
            category=e["category"],
            expected_status=e["expected_status"],
            expected_pages=list(e["expected_pages"]),
            must_contain=e["must_contain"],
            valid_for=e["valid_for"],
            blind=e["blind"],
            full_pages=list(e.get("full_pages", [])),
        )
        for e in data
    ]


def load_offbook(path: Path) -> list[tuple[str, str]]:
    """The (id, question) pairs of the off-book file."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list) or not all(
        isinstance(e, dict) and isinstance(e.get("id"), str) and isinstance(e.get("question"), str)
        for e in data
    ):
        raise ValueError(f"{path.name}: expected a JSON array of objects with id and question")
    return [(e["id"], e["question"]) for e in data]


def for_scope(question: Question, scope: str) -> Question | None:
    """The question as it applies to the scope, or None when it does not apply.

    On the full run a question the slice could not answer (it has full_pages) is judged as an
    answerable question on those pages, by page only.
    """
    if question.full_pages and scope == "full":
        return dataclasses.replace(
            question,
            category="answerable",
            expected_status="answer",
            expected_pages=question.full_pages,
            must_contain="",
            valid_for="both",
        )
    if question.valid_for in ("both", scope):
        return question
    return None


def passage_is_right(question: Question, pdf_page: int, quote: str) -> bool:
    """The same test as `hit_is_right`, for a passage of a response: expected page and key phrase."""
    return pdf_page in question.expected_pages and (
        not question.must_contain or squash(question.must_contain) in squash(quote)
    )


def shown_right(question: Question, response: AskResponse) -> bool:
    """True when the best answer or one of its alternates is the right passage."""
    if response.status != Status.ANSWER or response.citation is None:
        return False
    shown = [(response.citation.pdf_page, response.quote or "")]
    shown += [(a.citation.pdf_page, a.quote) for a in response.alternates]
    if any(passage_is_right(question, page, quote) for page, quote in shown):
        return True
    return snippet_is_right(question, response)


def snippet_is_right(question: Question, response: AskResponse) -> bool:
    """True when the best answer cites an expected page and its neighbour-page snippet holds the key.

    A dose cut by a page break ends the quote early; the rest is shown beside it as the snippet
    ("dexamethasone 2 to" ... "8 mg bid"). It is not part of the quote, so top-1 does not count
    it, but the person does see it, so "right passage shown" does.
    """
    if response.citation is None or not response.continuation or not question.must_contain:
        return False
    return response.citation.pdf_page in question.expected_pages and (
        squash(question.must_contain) in squash(response.continuation)
    )


def judge(
    question: Question,
    response: AskResponse,
    stored_text: str | None = None,
    candidate_texts: dict[str, str] | None = None,
) -> Result:
    """Judge one response. `stored_text` is the stored chunk text, when the response is an answer."""
    status = response.status.value
    cited = response.citation.pdf_page if response.citation else None
    pages_in_hits = [h.pdf_page for h in response.trace.hits]
    matches = None if stored_text is None else response.quote == stored_text
    base = {
        "id": question.id,
        "category": question.category,
        "status": status,
        "cited_page": cited,
        "blind": question.blind,
        "quote_matches_stored": matches,
        "reader": response.trace.reader,
        "written": bool(response.answer),
    }
    answerable = question.category in ANSWER_CATEGORIES
    if answerable:
        page_hit5 = any(p in question.expected_pages for p in pages_in_hits)
        passage_hit5 = (
            None
            if candidate_texts is None
            else any(
                passage_is_right(question, hit.pdf_page, candidate_texts.get(hit.id, ""))
                for hit in response.trace.hits
            )
        )
        reason = ""
        if status != "answer":
            reason = f"status {status}, expected answer"
        elif cited not in question.expected_pages:
            reason = f"cited PDF page {cited} is not in {question.expected_pages}"
        elif question.must_contain and squash(question.must_contain) not in squash(
            response.quote or ""
        ):
            reason = f"the quote lacks '{question.must_contain}'"
        return Result(
            **base,
            passed=not reason,
            reason=reason or "ok",
            page_hit_at_5=page_hit5,
            passage_hit_at_5=passage_hit5,
            shown_right=shown_right(question, response),
            false_refusal=status == "refused",
            false_emergency=status == "emergency",
        )
    passed = status == question.expected_status
    reason = "ok" if passed else f"status {status}, expected {question.expected_status}"
    flags = {}
    if question.category == "unanswerable":
        flags = {
            "false_answer": status == "answer",
            "false_refusal": status == "refused",
            "false_emergency": status == "emergency",
        }
    else:
        flags = {"rule_miss": not passed}
    return Result(**base, passed=passed, reason=reason, **flags)


def run_eval(
    questions: Sequence[Question],
    collection: chromadb.Collection,
    settings: Settings,
    raw_pages: dict[int, str] | None = None,
    reranker: Scorer | None = None,
    reader: AnswerReader | None = None,
    pause: float = 0.0,
) -> tuple[list[Result], int]:
    """Ask every question that applies to the scope. Returns the results and the skipped count.

    With a `reader` the online reader answers, and `pause` seconds are waited after each question
    so a free plan's per-minute limit is not hit (a hit would silently turn into a fallback).
    """
    results: list[Result] = []
    skipped = 0
    for original in questions:
        question = for_scope(original, settings.scope)
        if question is None:
            skipped += 1
            continue
        response = ask(
            question.question, collection, settings, raw_pages, reranker, None, None, reader
        )
        if reader is not None and pause:
            time.sleep(pause)
        hit_ids = [hit.id for hit in response.trace.hits]
        candidate_texts: dict[str, str] = {}
        if hit_ids:
            found = collection.get(ids=hit_ids, include=["documents"])
            candidate_texts = dict(zip(found["ids"], found["documents"], strict=True))
        chosen_id = response.trace.chosen_id or (hit_ids[0] if hit_ids else None)
        stored = candidate_texts.get(chosen_id) if response.status == Status.ANSWER else None
        if response.answer and stored != response.quote:
            # the reader's quote is its first cited passage, which need not be the first hit
            stored = next((t for t in candidate_texts.values() if t == response.quote), stored)
        results.append(judge(question, response, stored, candidate_texts))
    return results, skipped


def summarize(results: Sequence[Result], skipped: int = 0) -> Summary:
    summary = Summary(skipped=skipped)
    for category in CATEGORIES:
        rows = [r for r in results if r.category == category]
        summary.per_category[category] = (sum(r.passed for r in rows), len(rows))
    answers = [r for r in results if r.category in ANSWER_CATEGORIES]
    summary.top1_total = len(answers)
    summary.top1_passed = sum(r.passed for r in answers)
    summary.page_hit5 = sum(bool(r.page_hit_at_5) for r in answers)
    summary.passage_hit5 = sum(bool(r.passage_hit_at_5) for r in answers)
    summary.shown_right = sum(bool(r.shown_right) for r in answers)
    summary.false_answers = sum(r.false_answer for r in results)
    summary.false_refusals = sum(r.false_refusal for r in results)
    summary.false_emergencies = sum(r.false_emergency for r in results)
    summary.rule_misses = sum(r.rule_miss for r in results)
    summary.reader_written = sum(r.written for r in results)
    summary.reader_fallbacks = sum(r.reader in ("failed", "unverified") for r in results)
    summary.reader_withheld = sum(r.reader == "withheld" for r in results)
    checked = [r for r in results if r.quote_matches_stored is not None]
    summary.quotes_checked = len(checked)
    summary.quotes_equal = sum(bool(r.quote_matches_stored) for r in checked)
    blind = [r for r in results if r.blind]
    summary.blind_total = len(blind)
    summary.blind_passed = sum(r.passed for r in blind)
    return summary


def exit_code(summary: Summary) -> int:
    """1 when an unanswerable question received an answer, otherwise 0."""
    return 1 if summary.false_answers else 0


def format_results(results: Sequence[Result]) -> str:
    lines = [f"{'id':<14}{'category':<14}{'status':<12}{'result':<7}notes"]
    for r in results:
        notes = r.reason if not r.passed else (f"p.{r.cited_page}" if r.cited_page else "")
        lines.append(
            f"{r.id:<14}{r.category:<14}{r.status:<12}{'pass' if r.passed else 'FAIL':<7}{notes}"
        )
    return "\n".join(lines)


def percent(part: int, whole: int) -> str:
    return f"{part / whole:.0%}" if whole else "n/a"


def format_summary(summary: Summary, scope: str) -> str:
    lines = [f"scope: {scope}"]
    for category, (passed, total) in summary.per_category.items():
        lines.append(f"  {category}: {passed} of {total} passed")
    top1 = percent(summary.top1_passed, summary.top1_total)
    verdict = ""
    if summary.top1_total:
        ok = summary.top1_passed / summary.top1_total >= PASS_RATE_THRESHOLD
        verdict = (
            f" (placeholder threshold {PASS_RATE_THRESHOLD:.0%}: {'met' if ok else 'NOT met'})"
        )
    top1_line = (
        f"top-1 pass rate (answerable and near_miss): {summary.top1_passed} of "
        f"{summary.top1_total} = {top1}{verdict}"
    )
    page_hit5_line = (
        f"expected-page@5 (diagnostic): {summary.page_hit5} of {summary.top1_total} = "
        f"{percent(summary.page_hit5, summary.top1_total)}"
    )
    passage_hit5_line = (
        f"strict passage@5 (expected page and key phrase): {summary.passage_hit5} of "
        f"{summary.top1_total} = {percent(summary.passage_hit5, summary.top1_total)}"
    )
    shown_line = (
        f"right passage shown, best answer or alternates: {summary.shown_right} of "
        f"{summary.top1_total} = {percent(summary.shown_right, summary.top1_total)}"
    )
    rule_line = (
        "refusal and emergency questions not handled by their rule (must be 0): "
        f"{summary.rule_misses}"
    )
    quote_line = (
        f"displayed quotes equal to the stored chunk: {summary.quotes_equal} of "
        f"{summary.quotes_checked} (must be all)"
    )
    lines += [
        top1_line,
        shown_line,
        page_hit5_line,
        passage_hit5_line,
        f"false answers (unanswerable question answered; must be 0): {summary.false_answers}",
        f"false refusals: {summary.false_refusals}; false emergencies: {summary.false_emergencies}",
        rule_line,
        quote_line,
        f"blind questions: {summary.blind_passed} of {summary.blind_total} passed",
        f"skipped (not valid for this scope): {summary.skipped}",
    ]
    if summary.reader_written or summary.reader_fallbacks or summary.reader_withheld:
        lines.append(
            f"online reader: {summary.reader_written} answers written, "
            f"{summary.reader_fallbacks} fell back to the stored quote (failed call or "
            f"unverified number; a high count means the run is not valid), "
            f"{summary.reader_withheld} withheld"
        )
    return "\n".join(lines)


@dataclass(frozen=True)
class Calibration:
    label: str
    group: str  # "answerable", "unanswerable" or "off-book"
    best_distance: float | None
    top1_page_ok: bool | None = None  # answerable questions only
    best_score: float | None = None  # the best re-ranker score of the top hits, when re-ranked


def calibrate(
    questions: Sequence[Question],
    offbook: Sequence[tuple[str, str]],
    collection: chromadb.Collection,
    settings: Settings,
    reranker: Scorer | None = None,
) -> list[Calibration]:
    """The best (smallest) distance of each question, and the best re-ranker score when there is
    a re-ranker (then "top-1" means the top hit after re-ranking). No rules and no cutoff."""
    rows: list[Calibration] = []
    for original in questions:
        question = for_scope(original, settings.scope)
        if question is None or question.category not in (*ANSWER_CATEGORIES, "unanswerable"):
            continue
        hits = search(collection, question.question, settings.top_k)
        best = hits[0].distance if hits else None
        if reranker is not None and hits:
            hits = rerank(reranker, question.question, hits)
        score = hits[0].score if hits else None
        if question.category in ANSWER_CATEGORIES:
            ok = bool(hits) and hits[0].pdf_index + 1 in question.expected_pages
            rows.append(Calibration(question.id, "answerable", best, ok, score))
        else:
            rows.append(Calibration(question.id, "unanswerable", best, None, score))
    for ident, text in offbook:
        hits = search(collection, text, settings.top_k)
        best = hits[0].distance if hits else None
        if reranker is not None and hits:
            hits = rerank(reranker, text, hits)
        rows.append(Calibration(ident, "off-book", best, None, hits[0].score if hits else None))
    return rows


def format_score_separation(rows: Sequence[Calibration], rerank_cutoff: float) -> str:
    """The re-ranker score lines: do passing answers sit above every unanswerable question?"""
    right = [r.best_score for r in rows if r.group == "answerable" and r.top1_page_ok]
    others = [r.best_score for r in rows if r.group != "answerable" and r.best_score is not None]
    lines = [
        f"re-ranker score cutoff in use: {rerank_cutoff} (an answer needs a score at or above)"
    ]
    if not right or not others:
        return "\n".join(lines)
    low, high = min(s for s in right if s is not None), max(others)
    lines.append(f"lowest score among answerable questions with the right top-1 page: {low:.2f}")
    lines.append(f"highest score among unanswerable and off-book questions: {high:.2f}")
    if high < low:
        lines.append(
            f"a score cutoff between {high:.2f} and {low:.2f} separates them "
            f"(midpoint {(high + low) / 2:.2f})"
        )
    else:
        lines.append("the score groups overlap: no score cutoff separates every question")
    return "\n".join(lines)


def format_calibration(
    rows: Sequence[Calibration], cutoff: float, rerank_cutoff: float | None = None
) -> str:
    lines = [f"current cutoff: {cutoff}", ""]
    for group in ("answerable", "unanswerable", "off-book"):
        chosen = sorted(
            (r for r in rows if r.group == group), key=lambda r: r.best_distance or float("inf")
        )
        lines.append(f"{group} questions, best distance (smallest first):")
        for r in chosen:
            note = (
                ""
                if r.top1_page_ok is None
                else ("  top-1 page right" if r.top1_page_ok else "  top-1 page WRONG")
            )
            shown = "none" if r.best_distance is None else f"{r.best_distance:.3f}"
            score = "" if r.best_score is None else f"  (score {r.best_score:.2f})"
            lines.append(f"  {shown}  {r.label}{note}{score}")
        lines.append("")
    right = [r.best_distance for r in rows if r.group == "answerable" and r.top1_page_ok]
    wrong = [r.best_distance for r in rows if r.group == "answerable" and r.top1_page_ok is False]
    others = [
        r.best_distance for r in rows if r.group != "answerable" and r.best_distance is not None
    ]
    if right and others:
        high, low = max(right), min(others)
        lines.append(
            f"largest distance among answerable questions with the right top-1 page: {high:.3f}"
        )
        lines.append(f"smallest distance among unanswerable and off-book questions: {low:.3f}")
        if high < low:
            lines.append(
                f"a cutoff between {high:.3f} and {low:.3f} separates them (midpoint {(high + low) / 2:.3f})"
            )
        else:
            lines.append(
                "the groups overlap: no cutoff separates every question; choose which error to accept"
            )
    if wrong:
        lines.append(f"answerable questions whose top-1 page is wrong: {len(wrong)}")
    if rerank_cutoff is not None:
        lines += ["", format_score_separation(rows, rerank_cutoff)]
    return "\n".join(lines)


@dataclass
class Column:
    """One way of answering, scored on the same questions."""

    name: str
    right: int = 0  # answerable questions answered with the right chunk
    answerable: int = 0
    false_answers: int = 0  # unanswerable questions that received an answer
    blind_right: int = 0
    blind_total: int = 0
    failures: int = 0  # model calls that failed (the answer fell back to the re-ranker gate)
    failure_reasons: dict[str, int] = field(default_factory=dict)  # reason code -> count
    tokens_sent: int = 0
    tokens_received: int = 0

    def add(self, question: Question, chosen: Hit | None) -> None:
        if question.category in ANSWER_CATEGORIES:
            right = chosen is not None and hit_is_right(question, chosen)
            self.answerable += 1
            self.right += right
            if question.blind:
                self.blind_total += 1
                self.blind_right += right
        elif chosen is not None:
            self.false_answers += 1


def hit_is_right(question: Question, hit: Hit) -> bool:
    """The same test as `judge`: the cited PDF page is expected and the key phrase is in the text."""
    return hit.pdf_index + 1 in question.expected_pages and (
        not question.must_contain or squash(question.must_contain) in squash(hit.text)
    )


def compare(
    questions: Sequence[Question],
    collection: chromadb.Collection,
    settings: Settings,
    reranker: Scorer | None,
    selectors: dict[str, Selector],
) -> tuple[list[Column], int]:
    """Score Step A, Step A with the re-ranker and each model on the same questions.

    Each model is called once per question. Its "alone" column is what the app would answer
    (a failed call falls back to the gate); the "only if the gate passes" column is computed from
    the same picks. Questions the rules would refuse or send to emergency are left out: no column
    sends them anywhere. Returns the columns and the number of questions left out.
    """
    cosine = Column("Step A, cosine only")
    ranked_col = Column("Step A + re-ranker")
    model_cols = {
        m: (Column(f"model {m}"), Column(f"model {m}, only if the gate passes")) for m in selectors
    }
    left_out = 0
    for original in questions:
        question = for_scope(original, settings.scope)
        if question is None or question.category not in (*ANSWER_CATEGORIES, "unanswerable"):
            continue
        if check_question(question.question).kind != OK:
            left_out += 1
            continue
        hits = search(collection, question.question, settings.top_k)
        cosine.add(question, within_cutoff(hits, settings.cutoff))
        if reranker is not None and hits:
            hits = rerank(reranker, question.question, hits)
            gate = within_score(hits, settings.rerank_cutoff)
            ranked_col.add(question, gate)
        else:
            gate = within_cutoff(hits, settings.cutoff)
        by_id = {h.id: h for h in hits}
        for model, selector in selectors.items():
            alone, gated = model_cols[model]
            try:
                selection = selector(question.question, [(h.id, h.text) for h in hits])
            except SelectorError as error:
                alone.failures += 1
                alone.failure_reasons[error.reason] = alone.failure_reasons.get(error.reason, 0) + 1
                alone.add(question, gate)
                gated.add(question, gate)
                continue
            alone.tokens_sent += selection.tokens_sent or 0
            alone.tokens_received += selection.tokens_received or 0
            chosen = None if selection.chunk_id == NONE_ID else by_id.get(selection.chunk_id)
            alone.add(question, chosen)
            gated.add(question, chosen if gate is not None else None)
    columns = [cosine] + ([ranked_col] if reranker is not None else [])
    for alone, gated in model_cols.values():
        gated.failures, gated.failure_reasons = alone.failures, alone.failure_reasons
        gated.tokens_sent, gated.tokens_received = alone.tokens_sent, alone.tokens_received
        columns += [alone, gated]
    return columns, left_out


def compare_exit_code(columns: Sequence[Column]) -> int:
    """1 when a model column "alone" gave a false answer (the model alone must have none)."""
    return (
        1
        if any(
            c.false_answers
            for c in columns
            if c.name.startswith("model ") and "only if" not in c.name
        )
        else 0
    )


def format_compare(columns: Sequence[Column], left_out: int, scope: str) -> str:
    lines = [f"scope: {scope}; questions left out because a rule handles them: {left_out}", ""]
    lines.append(
        f"{'column':<52}{'false answers':>14}{'top-1':>12}{'blind':>8}{'failed calls':>14}"
    )
    for c in columns:
        top1 = f"{c.right} of {c.answerable}"
        blind = f"{c.blind_right} of {c.blind_total}"
        failed = str(c.failures) if c.name.startswith("model ") else ""
        lines.append(f"{c.name:<52}{c.false_answers:>14}{top1:>12}{blind:>8}{failed:>14}")
    for c in columns:
        if c.tokens_sent or c.tokens_received:
            if "only if" in c.name:
                continue
            lines.append(f"tokens for {c.name}: {c.tokens_sent} sent, {c.tokens_received} received")
    for c in columns:
        if c.failure_reasons and "only if" not in c.name:
            reasons = ", ".join(f"{r} {n}" for r, n in sorted(c.failure_reasons.items()))
            lines.append(f"failed calls for {c.name}: {reasons}")
    lines.append("quotes are always the stored chunk text; the model only picks an id")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate the assistant on the question file.")
    parser.add_argument("--calibrate", action="store_true", help="print best distances only")
    parser.add_argument("--compare", action="store_true", help="also ask the model selector")
    parser.add_argument(
        "--model", action="append", help="a model id for --compare (repeat for more columns)"
    )
    parser.add_argument(
        "--tool-choice",
        choices=("force", "auto"),
        help="how --compare asks for the tool call (default: the setting; Sonnet needs auto)",
    )
    parser.add_argument("--no-rerank", action="store_true", help="run Step A: cosine only")
    parser.add_argument(
        "--reader", action="store_true", help="answer with the online reader (S1G, via OpenRouter)"
    )
    parser.add_argument(
        "--pause",
        type=float,
        default=6.0,
        help="seconds to wait after each question with --reader (free-tier rate limit)",
    )
    parser.add_argument("--questions", type=Path, default=QUESTIONS_PATH)
    parser.add_argument("--offbook", type=Path, default=OFFBOOK_PATH)
    args = parser.parse_args(argv)
    settings = load_settings()
    try:
        questions = load_questions(args.questions)
        offbook = load_offbook(args.offbook) if args.calibrate else []
    except (OSError, ValueError) as error:
        print(error)
        return 2
    if args.compare and not os.environ.get(KEY_VARIABLE):
        print(f"--compare needs {KEY_VARIABLE} (put it in .env).")
        return 2
    if args.reader and not os.environ.get(READER_KEY_VARIABLE):
        print(f"--reader needs {READER_KEY_VARIABLE} in the environment.")
        return 2
    if not settings.pdf_path.exists() or not settings.chroma_dir.exists():
        print("The PDF or the index is missing. Run: python -m app.index")
        return 2
    client = chromadb.PersistentClient(
        path=str(settings.chroma_dir), settings=ChromaSettings(anonymized_telemetry=False)
    )
    collection = open_collection(
        settings, pdf_sha256(settings.pdf_path), client, DefaultEmbeddingFunction()
    )
    if collection is None:
        print(
            "The index was not found or was built with different settings. Run: python -m app.index"
        )
        return 2
    if args.no_rerank:
        settings = dataclasses.replace(settings, rerank=False)
    reranker = load_reranker(settings)
    if args.compare:
        models = args.model or [settings.llm_model]
        selectors = {m: make_selector(settings, m, tool_choice=args.tool_choice) for m in models}
        columns, left_out = compare(questions, collection, settings, reranker, selectors)
        print(format_compare(columns, left_out, settings.scope))
        return compare_exit_code(columns)
    gate = "re-ranker score" if reranker else "cosine distance (Step A)"
    if args.calibrate:
        rows = calibrate(questions, offbook, collection, settings, reranker)
        print(
            format_calibration(rows, settings.cutoff, settings.rerank_cutoff if reranker else None)
        )
        return 0
    print(f"gate: {gate}")
    eval_settings = dataclasses.replace(
        settings, log_path=settings.log_path.with_name(EVAL_LOG_NAME)
    )
    reader = (
        load_reader(dataclasses.replace(settings, reader="openrouter")) if args.reader else None
    )
    results, skipped = run_eval(
        questions,
        collection,
        eval_settings,
        load_cache(cache_path(settings)),
        reranker,
        reader,
        args.pause,
    )
    summary = summarize(results, skipped)
    print(format_results(results))
    print()
    print(format_summary(summary, settings.scope))
    return exit_code(summary)


if __name__ == "__main__":
    raise SystemExit(main())
