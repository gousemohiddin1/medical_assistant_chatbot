"""The answer path: question in, one AskResponse out.

Order of checks: emergency and refusal rules first (no search, no quote), then "is the index
there", then the search and the cutoff. Milestone 1 returns the best chunk exactly as stored; no
text is generated. Up to `alternates` more stored chunks follow it, each with its own citation.
Every response carries a request id and a trace, and one JSON line is logged.
"""

import json
import logging
import sys
import threading
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

import chromadb
from pydantic import BaseModel, Field

from app.abbreviations import definitions, expand_question
from app.config import Settings
from app.extract import clean_text, contains_dose, ends_in_open_number, has_print_references
from app.keyword import hybrid_search
from app.policy import (
    CONTINUES_NEXT,
    CONTINUES_PREV,
    DOSE_WARNING,
    NAME_NOTE,
    NO_ANSWER,
    OK,
    PLACEHOLDER_DOSE_NOTE,
    PLACEHOLDER_NOTE,
    PRINT_REFERENCES_NOTE,
    UNAVAILABLE,
    Verdict,
    build_framing,
    check_question,
    contains_patient_details,
    message_for,
    where_text,
)
from app.pool import build_pool
from app.reader import AnswerReader, ReaderError, numbers_unsupported
from app.reader import Passage as ReaderPassage
from app.rerank import Scorer, rerank
from app.search import Hit, search, within_cutoff, within_score
from app.select import NONE_ID, Selector, SelectorError
from app.terms import (
    book_names_for,
    chunk_counts,
    missing_rare_words,
    with_brands_of_found_generics,
)

SNIPPET_CHARS = 300

WARNING_PLACEHOLDER = "placeholder"
WARNING_DOSE = "dose"
WARNING_PRINT_REFS = "print_refs"
WARNING_CONTINUES_NEXT = "continues_next"
WARNING_CONTINUES_PREV = "continues_prev"


class Status(StrEnum):
    ANSWER = "answer"
    NO_ANSWER = "no_answer"
    REFUSED = "refused"
    EMERGENCY = "emergency"
    UNAVAILABLE = "unavailable"


class Citation(BaseModel):
    doc_name: str
    page_label: str
    pdf_page: int  # the 1-based PDF page: pdf_index plus 1


class PlaceholderInfo(BaseModel):
    kind: str  # "Table" or "Figure"
    id: str  # such as "171-4"
    title: str


class Passage(BaseModel):
    """One more stored chunk shown under the best answer, with its own citation and notes."""

    framing: str
    quote: str
    citation: Citation
    warnings: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    continuation: str | None = None
    placeholders: list[PlaceholderInfo] = Field(default_factory=list)


class TraceHit(BaseModel):
    id: str
    distance: float
    page_label: str
    pdf_page: int
    score: float | None = None  # the re-ranker's score, when the hits were re-ranked


class Trace(BaseModel):
    rule_name: str | None = None
    reason_code: str | None = None
    hits: list[TraceHit] = Field(default_factory=list)
    cutoff: float  # the cutoff of the gate that was used: a distance or a re-ranker score
    gate: str = "cosine"  # "rerank" when the re-ranker scored the hits, otherwise "cosine"
    # "llm" (the model chose), "llm_failed" (fell back), "withheld" (the question looked like it
    # held a person's details, so it was not sent) or "local"
    selector: str = "local"
    chosen_id: str | None = None  # the id the model returned ("none" included), when it chose
    llm_model: str | None = None
    selector_error: str | None = None  # a short reason code when the model call failed
    query_rewrite: str = "disabled"  # disabled, used, unchanged, withheld or failed
    query_rewrite_error: str | None = None
    tokens_sent: int | None = None
    tokens_received: int | None = None
    # Milliseconds. search_ms includes embedding the question; a stage that did not run is None.
    total_ms: float | None = None
    search_ms: float | None = None
    rewrite_ms: float | None = None
    rerank_ms: float | None = None
    select_ms: float | None = None
    missing_rare_words: int = 0  # rare question words the best passage lacked (refused)
    # The online reader: "local" (not used), "openrouter" (it answered), "no_answer" (it found nothing in
    # the passages), "failed" (fell back), "unverified" (a number was not in its sources, fell back)
    # or "withheld" (the question looked like it held a person's details, so it was not sent).
    reader: str = "local"
    reader_error: str | None = None  # a short reason code, never text
    reader_queries: int = 0  # how many search queries the planner gave (the question included)
    reader_pool: int = 0  # passages the reader saw
    reader_cited: int = 0  # passages the answer used
    plan_ms: float | None = None
    read_ms: float | None = None
    question_chars: int  # the length only: the question text is never in a trace


class AskResponse(BaseModel):
    status: Status
    request_id: str
    framing: str | None = None
    quote: str | None = None
    message: str | None = None
    raw_page_text: str | None = None
    citation: Citation | None = None
    warnings: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)  # ready-to-show text for each warning
    name_notes: list[str] = Field(
        default_factory=list
    )  # written answers: "you asked X, the book says Y"
    continuation: str | None = None
    placeholders: list[PlaceholderInfo] = Field(default_factory=list)
    alternates: list[Passage] = Field(default_factory=list)  # answer only: the next-best passages
    reason_code: str | None = None
    answer: str | None = (
        None  # the reader's written answer; the quote and alternates are its sources
    )
    answer_gaps: str | None = None  # parts of the question the sources do not cover
    trace: Trace


def may_hold_dose(hit: Hit) -> bool:
    """True when the chunk holds a dose, or ends on a dose that the page break cut before its unit."""
    return contains_dose(hit.text) or (hit.continues_next and ends_in_open_number(hit.text))


def warnings_for(hit: Hit) -> list[str]:
    """The warning codes for a quote, from the chunk's own text and stored flags."""
    found = []
    if hit.placeholders:
        found.append(WARNING_PLACEHOLDER)
    if may_hold_dose(hit):
        found.append(WARNING_DOSE)
    if has_print_references(hit.text):
        found.append(WARNING_PRINT_REFS)
    if hit.continues_next:
        found.append(WARNING_CONTINUES_NEXT)
    if hit.continues_prev:
        found.append(WARNING_CONTINUES_PREV)
    return found


def notes_for(hit: Hit, warnings: list[str], where: str) -> list[str]:
    """The note text for each warning. A placeholder next to a dose gets the dosing wording."""
    with_dose = WARNING_DOSE in warnings
    notes: list[str] = []
    for code in warnings:
        if code == WARNING_PLACEHOLDER:
            template = PLACEHOLDER_DOSE_NOTE if with_dose else PLACEHOLDER_NOTE
            notes += [template.format(kind=p.kind, id=p.id, where=where) for p in hit.placeholders]
        elif code == WARNING_DOSE:
            notes.append(DOSE_WARNING)
        elif code == WARNING_PRINT_REFS:
            notes.append(PRINT_REFERENCES_NOTE)
        elif code == WARNING_CONTINUES_NEXT:
            notes.append(CONTINUES_NEXT.format(where=where))
        elif code == WARNING_CONTINUES_PREV:
            notes.append(CONTINUES_PREV.format(where=where))
    return notes


def continuation_snippet(hit: Hit, raw_pages: dict[int, str] | None) -> str | None:
    """A short piece of the neighbouring page, for a dose chunk that may be cut at a page edge.

    The start of the next page when the chunk continues next (preferred), otherwise the end of
    the previous page. None when the chunk has no dose or no cue, or the neighbour is not in the
    cache (a page outside the slice). It is shown apart from the quote and is never part of it.
    A chunk that ends on a number with no unit ("dexamethasone 2 to") counts as a dose too: the
    unit was cut off by the page break, so the dose pattern cannot see it (see `may_hold_dose`).
    """
    if not raw_pages or not may_hold_dose(hit):
        return None
    if hit.continues_next:
        raw = raw_pages.get(hit.pdf_index + 1)
        text = clean_text(raw) if raw else ""
        if not text:
            return None
        return text if len(text) <= SNIPPET_CHARS else text[:SNIPPET_CHARS].rsplit(" ", 1)[0] + "…"
    if hit.continues_prev:
        raw = raw_pages.get(hit.pdf_index - 1)
        text = clean_text(raw) if raw else ""
        if not text:
            return None
        if len(text) <= SNIPPET_CHARS:
            return text
        return "…" + text[-SNIPPET_CHARS:].split(" ", 1)[-1]
    return None


def answer_from(hit: Hit, raw_pages: dict[int, str] | None) -> dict:
    """The fields of an `answer` response for the best hit."""
    pdf_page = hit.pdf_index + 1
    warnings = warnings_for(hit)
    where = where_text(hit.page_label, pdf_page)
    return {
        "framing": build_framing(hit.page_label, pdf_page, hit.doc_name),
        "quote": hit.text,
        "raw_page_text": (raw_pages or {}).get(hit.pdf_index),
        "citation": Citation(doc_name=hit.doc_name, page_label=hit.page_label, pdf_page=pdf_page),
        "warnings": warnings,
        "notes": notes_for(hit, warnings, where),
        "continuation": continuation_snippet(hit, raw_pages),
        "placeholders": [
            PlaceholderInfo(kind=p.kind, id=p.id, title=p.title) for p in hit.placeholders
        ],
    }


def alternates_for(
    best: Hit,
    hits: list[Hit],
    settings: Settings,
    raw_pages: dict[int, str] | None,
    reranked: bool,
) -> list[Passage]:
    """The next-best passages to show under the best answer, in the order of `hits`.

    Each is a stored chunk with its own citation and notes, so the dose, table and page-edge
    notes apply to it exactly as they do to the best one. A hit is skipped when it is the best
    hit, or has the same text as one already shown (the book repeats a few passages across a
    page break). Without the re-ranker a hit must also be within the cosine cutoff.
    """
    found: list[Passage] = []
    seen = {best.text}
    for hit in hits:
        if len(found) >= settings.alternates:
            break
        if hit.id == best.id or hit.text in seen:
            continue
        if not reranked and hit.distance > settings.cutoff:
            continue
        seen.add(hit.text)
        fields = answer_from(hit, raw_pages)
        fields.pop("raw_page_text")
        found.append(Passage(**fields))
    return found


def elapsed_ms(since: float) -> float:
    """Milliseconds since a `time.perf_counter()` reading, to one decimal."""
    return round((time.perf_counter() - since) * 1000, 1)


def trace_hits(hits: list[Hit]) -> list[TraceHit]:
    return [
        TraceHit(
            id=h.id,
            distance=h.distance,
            page_label=h.page_label,
            pdf_page=h.pdf_index + 1,
            score=h.score,
        )
        for h in hits
    ]


def local_answer(
    question: str,
    collection: chromadb.Collection,
    settings: Settings,
    raw_pages: dict[int, str] | None,
    reranker: Scorer | None,
    selector: Selector | None,
    query_rewriter: Callable[[str], str] | None,
    request_id: str,
    trace: Trace,
) -> AskResponse:
    """The local answer: search, gate, optional model pick, and the stored chunk as the quote."""
    trace.gate, trace.cutoff = "cosine", settings.cutoff  # undo what a failed reader attempt set
    stage = time.perf_counter()
    spelled = expand_question(question, definitions(collection)) if settings.expand else question
    rewritten = question
    if query_rewriter is not None and reranker is not None and settings.hybrid:
        if contains_patient_details(question):
            trace.query_rewrite = "withheld"
        else:
            stage = time.perf_counter()
            try:
                rewritten = query_rewriter(question)
                trace.query_rewrite = (
                    "used" if rewritten.casefold() != question.casefold() else "unchanged"
                )
            except SelectorError as error:
                trace.query_rewrite = "failed"
                trace.query_rewrite_error = error.reason
            except Exception:  # noqa: BLE001 - a rewrite failure falls back to the original
                trace.query_rewrite = "failed"
                trace.query_rewrite_error = "unexpected"
            trace.rewrite_ms = elapsed_ms(stage)
    rewritten_spelled = (
        expand_question(rewritten, definitions(collection)) if settings.expand else rewritten
    )
    alternatives = list(dict.fromkeys((spelled, rewritten, rewritten_spelled)))
    alternatives = [text for text in alternatives if text != question]
    if reranker is not None and settings.hybrid:
        hits = hybrid_search(collection, question, settings.top_k, alternatives)
    else:
        hits = search(collection, question, settings.top_k)
    trace.search_ms = elapsed_ms(stage)
    if reranker is not None and hits:
        stage = time.perf_counter()
        try:
            hits = rerank(reranker, spelled, hits)
            trace.gate, trace.cutoff = "rerank", settings.rerank_cutoff
        except Exception:  # noqa: BLE001 - a scorer failure must fall back to Step A, not crash
            print("warning: the re-ranker failed; using cosine distance", file=sys.stderr)
        trace.rerank_ms = elapsed_ms(stage)
    trace.hits = trace_hits(hits)
    if trace.gate == "rerank":
        best = within_score(hits, settings.rerank_cutoff)
    else:
        best = within_cutoff(hits, settings.cutoff)
    if selector is not None and hits:
        if contains_patient_details(question):
            # Nothing leaves the machine: the local answer stands and the trace says why.
            trace.selector, trace.selector_error = "withheld", "patient_details"
        else:
            stage = time.perf_counter()
            best = select_hit(selector, question, hits, trace, best)
            trace.select_ms = elapsed_ms(stage)
    if best is not None and settings.rare_chunks >= 0:
        lacking = missing_rare_words(
            question,
            best.text,
            chunk_counts(collection),
            settings.rare_chunks,
            int(settings.uncommon_share * collection.count()),
        )
        if lacking:
            trace.missing_rare_words = len(lacking)  # the count only, never the words
            best = None
    if best is None:
        response = AskResponse(
            status=Status.NO_ANSWER, request_id=request_id, message=NO_ANSWER, trace=trace
        )
    else:
        response = AskResponse(
            status=Status.ANSWER,
            request_id=request_id,
            trace=trace,
            alternates=alternates_for(best, hits, settings, raw_pages, trace.gate == "rerank"),
            **answer_from(best, raw_pages),
        )
    return response


def read_answer(
    question: str,
    collection: chromadb.Collection,
    settings: Settings,
    raw_pages: dict[int, str] | None,
    reranker: Scorer,
    reader: AnswerReader,
    request_id: str,
    trace: Trace,
) -> AskResponse | None:
    """The online reader's answer, or "I don't know", or None when the local answer must decide.

    None means: the question was withheld (it may hold a person's details), the search or a model
    call failed, or the answer held a number that its sources do not. The trace says which.
    Passages are shown exactly as stored: the first one it used is the quote, the rest follow as
    alternates. The reader alone decides "I don't know" here (measured: 39 of 40 unanswerable
    questions refused, the one answer being a dose the book does hold).
    """
    if contains_patient_details(question):
        trace.reader, trace.reader_error = "withheld", "patient_details"
        return None
    stage = time.perf_counter()
    try:
        queries = reader.plan(question)
    except Exception as error:  # noqa: BLE001 - a planner failure means a plain search, not a crash
        queries = [question]
        trace.reader_error = "plan_" + (
            error.reason if isinstance(error, ReaderError) else "unexpected"
        )
    trace.plan_ms, trace.reader_queries = elapsed_ms(stage), len(queries)
    stage = time.perf_counter()
    try:
        known = definitions(collection) if settings.expand else {}
        hits = build_pool(collection, reranker, settings, queries, known)
    except Exception:  # noqa: BLE001 - a search failure falls back to the local answer
        trace.reader, trace.reader_error = "failed", "search"
        return None
    trace.search_ms, trace.hits = elapsed_ms(stage), trace_hits(hits)
    trace.gate, trace.cutoff, trace.reader_pool = "reader", settings.rerank_cutoff, len(hits)
    if not hits:
        return None
    passages = [
        ReaderPassage(
            f"c{number}",
            where_text(hit.page_label, hit.pdf_index + 1),
            hit.context.rstrip(": "),
            hit.text,
        )
        for number, hit in enumerate(hits, start=1)
    ]
    stage = time.perf_counter()
    try:
        reading = reader.read(question, passages)
    except Exception as error:  # noqa: BLE001 - a reader failure falls back to the local answer
        trace.reader = "failed"
        trace.reader_error = error.reason if isinstance(error, ReaderError) else "unexpected"
        trace.read_ms = elapsed_ms(stage)
        return None
    trace.read_ms, trace.llm_model = elapsed_ms(stage), reading.model
    trace.tokens_sent, trace.tokens_received = reading.tokens_sent, reading.tokens_received
    if reading.answer is None:
        trace.reader = "no_answer"
        return AskResponse(
            status=Status.NO_ANSWER, request_id=request_id, message=NO_ANSWER, trace=trace
        )
    by_id = {passage.id: hit for passage, hit in zip(passages, hits, strict=True)}
    cited = [by_id[source] for source in reading.source_ids]
    if numbers_unsupported(reading.answer, [hit.text for hit in cited]):
        trace.reader, trace.reader_error = "unverified", "number_not_in_sources"
        return None
    if settings.rare_chunks >= 0:
        # The same rare-word rule as the local answer, applied to everything the answer cited: a
        # rare word of the question (a drug the book never names) must be in the cited passages, or
        # be a brand name whose generic name is. Otherwise the answer is about something else.
        # Only the strict half of the rule: the model reads several passages and rewords, so the
        # "two uncommon words together" half (made for one wrong page) refused good answers.
        lacking = missing_rare_words(
            question,
            with_brands_of_found_generics(" ".join(hit.text for hit in cited), queries),
            chunk_counts(collection),
            settings.rare_chunks,
        )
        if lacking:
            trace.missing_rare_words = len(lacking)  # the count only, never the words
            trace.reader, trace.reader_error = "unverified", "term_not_in_sources"
            return None
    best, rest = cited[0], cited[1:]
    fields = answer_from(best, raw_pages)
    if WARNING_DOSE not in fields["warnings"] and (
        contains_dose(reading.answer) or any(may_hold_dose(hit) for hit in rest)
    ):
        fields["warnings"] = [*fields["warnings"], WARNING_DOSE]
        where = where_text(best.page_label, best.pdf_index + 1)
        fields["notes"] = notes_for(best, fields["warnings"], where)
    others = []
    for hit in rest:
        extra = answer_from(hit, raw_pages)
        extra.pop("raw_page_text")
        others.append(Passage(**extra))
    trace.reader, trace.reader_cited = "openrouter", len(cited)
    name_notes = [
        NAME_NOTE.format(asked=asked, book=book)
        for asked, book in book_names_for(question, queries, " ".join(hit.text for hit in cited))
    ]
    return AskResponse(
        status=Status.ANSWER,
        request_id=request_id,
        trace=trace,
        answer=reading.answer,
        answer_gaps=reading.not_covered or None,
        name_notes=name_notes,
        alternates=others,
        **fields,
    )


def ask(
    question: str,
    collection: chromadb.Collection | None,
    settings: Settings,
    raw_pages: dict[int, str] | None = None,
    reranker: Scorer | None = None,
    selector: Selector | None = None,
    query_rewriter: Callable[[str], str] | None = None,
    reader: AnswerReader | None = None,
) -> AskResponse:
    """Answer one question. The question length limit belongs to the API, not to this function.

    With a `reranker` the search results are re-ordered by its score and the score decides
    "I don't know". Without one (or if it fails) the cosine distance decides, as in Step A.

    With a `selector` (the optional model) the model picks one of the hits by id, or none, and
    that pick decides alone. If the model call fails, the answer falls back to the gate above and
    the trace says so. The model never writes the quote: the stored chunk is printed.

    With a `reader` (the optional online reader) the question is first planned and read: the answer
    is written by the model from up to 12 stored passages, which are shown as its sources. Any
    failure, a withheld question or an unverified number falls back to the local answer above.
    """
    started = time.perf_counter()
    request_id = uuid.uuid4().hex
    verdict = check_question(question)
    trace = Trace(
        rule_name=verdict.rule_name,
        reason_code=verdict.reason_code,
        cutoff=settings.cutoff,
        question_chars=len(question),
    )
    if verdict.kind != OK:
        response = rule_response(verdict, request_id, trace)
    elif collection is None:
        response = AskResponse(
            status=Status.UNAVAILABLE, request_id=request_id, message=UNAVAILABLE, trace=trace
        )
    else:
        response = None
        if reader is not None and reranker is not None and settings.hybrid:
            response = read_answer(
                question, collection, settings, raw_pages, reranker, reader, request_id, trace
            )
        if response is None:
            response = local_answer(
                question, collection, settings, raw_pages, reranker, selector, query_rewriter,
                request_id, trace,
            )  # fmt: skip
    response.trace.total_ms = elapsed_ms(started)
    try:
        log_trace(response, settings, question)
    except Exception:  # noqa: BLE001 - logging is best effort and must not change the answer
        print("warning: the log line could not be written", file=sys.stderr)
    return response


def select_hit(
    selector: Selector, question: str, hits: list[Hit], trace: Trace, fallback: Hit | None
) -> Hit | None:
    """The hit the model chose (None for "none"), or `fallback` when the model call failed."""
    try:
        selection = selector(question, [(h.id, h.text) for h in hits])
        chosen = {h.id: h for h in hits}.get(selection.chunk_id)
        if chosen is None and selection.chunk_id != NONE_ID:
            raise SelectorError("bad_id")  # the model named something it was not given
    except SelectorError as error:
        trace.selector, trace.selector_error = "llm_failed", error.reason
        return fallback
    except Exception:  # noqa: BLE001 - a selector bug must fall back to Step A, not crash
        trace.selector, trace.selector_error = "llm_failed", "unexpected"
        return fallback
    trace.selector, trace.chosen_id, trace.llm_model = "llm", selection.chunk_id, selection.model
    trace.tokens_sent, trace.tokens_received = selection.tokens_sent, selection.tokens_received
    return chosen


def rule_response(verdict: Verdict, request_id: str, trace: Trace) -> AskResponse:
    """The response for an emergency or a refusal: a fixed message, no search, no quote."""
    status = Status.EMERGENCY if verdict.kind == "emergency" else Status.REFUSED
    return AskResponse(
        status=status,
        request_id=request_id,
        message=message_for(verdict),
        reason_code=verdict.reason_code,
        trace=trace,
    )


_LOGGER_LOCK = (
    threading.Lock()
)  # /ask runs on worker threads: two first requests must not both add a handler


def file_logger(path: Path) -> logging.Logger:
    """A standard-library logger that appends bare JSON lines to `path` (one per path)."""
    logger = logging.getLogger(f"clinic.ask.{path}")
    with _LOGGER_LOCK:
        if not logger.handlers:
            path.parent.mkdir(parents=True, exist_ok=True)
            handler = logging.FileHandler(path, encoding="utf-8")
            handler.setFormatter(logging.Formatter("%(message)s"))
            logger.addHandler(handler)
            logger.setLevel(logging.INFO)
            logger.propagate = False
    return logger


def log_trace(response: AskResponse, settings: Settings, question: str | None = None) -> None:
    """Write one JSON line for this response. The question is included only when debug is on."""
    record: dict[str, object] = {"time": datetime.now(UTC).isoformat(timespec="seconds")}
    record["request_id"] = response.request_id
    record["status"] = response.status.value
    record["rule_name"] = response.trace.rule_name
    record["reason_code"] = response.trace.reason_code
    record["hits"] = [
        {"id": h.id, "distance": round(h.distance, 4), "page_label": h.page_label}
        | ({} if h.score is None else {"score": round(h.score, 3)})
        for h in response.trace.hits
    ]
    record["gate"] = response.trace.gate
    if response.trace.missing_rare_words:
        record["missing_rare_words"] = response.trace.missing_rare_words
    record["selector"] = response.trace.selector
    if response.trace.selector != "local":
        record["llm_model"] = response.trace.llm_model
        record["chosen_id"] = response.trace.chosen_id
        record["selector_error"] = response.trace.selector_error
        record["tokens_sent"] = response.trace.tokens_sent
        record["tokens_received"] = response.trace.tokens_received
    if response.trace.query_rewrite != "disabled":
        record["query_rewrite"] = response.trace.query_rewrite
        if response.trace.query_rewrite_error:
            record["query_rewrite_error"] = response.trace.query_rewrite_error
    if response.trace.reader != "local" or response.trace.reader_error:
        record["reader"] = response.trace.reader
        record["reader_error"] = response.trace.reader_error
        record["reader_counts"] = {
            "queries": response.trace.reader_queries,
            "pool": response.trace.reader_pool,
            "cited": response.trace.reader_cited,
        }
        record["llm_model"] = response.trace.llm_model
        record["tokens_sent"] = response.trace.tokens_sent
        record["tokens_received"] = response.trace.tokens_received
    record["timing_ms"] = {
        name: value
        for name, value in (
            ("total", response.trace.total_ms),
            ("search", response.trace.search_ms),
            ("rewrite", response.trace.rewrite_ms),
            ("rerank", response.trace.rerank_ms),
            ("select", response.trace.select_ms),
            ("plan", response.trace.plan_ms),
            ("read", response.trace.read_ms),
        )
        if value is not None
    }
    record["cutoff"] = response.trace.cutoff
    record["question_chars"] = response.trace.question_chars
    if settings.debug and question is not None:
        record["question"] = question
    file_logger(settings.log_path).info(json.dumps(record, ensure_ascii=False))
