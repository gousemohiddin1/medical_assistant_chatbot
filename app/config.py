"""All settings in one place, and the helpers that depend on them.

Settings are read from the environment; `load_settings()` first loads `.env` from the repository
root (values already in the shell win).
Values marked "spike" come from docs/designs/spike_decisions.md.
"""

import hashlib
import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"
SCOPES = ("slice", "full")
SELECTORS = ("local", "llm")
READERS = ("local", "openrouter")
TOOL_CHOICES = ("force", "auto")
DOC_NAME = "Merck Manual 19th ed."  # the name shown in every framing line and citation
HASH_LENGTH = 8
HASH_READ_BYTES = 1024 * 1024

PageRange = tuple[int, int]

# Spike step 10: 5 ranges, 188 pages, inclusive 1-based PDF pages.
SLICE_RANGES: tuple[PageRange, ...] = (
    (1241, 1280),
    (1801, 1840),
    (2041, 2080),
    (2401, 2440),
    (3646, 3673),
)
# Spike step 10: the front matter with the table of contents, and Appendices I to III with
# the back-of-book index.
EXCLUDED_RANGES: tuple[PageRange, ...] = ((1, 62), (3674, 4114))
# Spike step 6: the sentence splitter does not cut after these.
ABBREVIATIONS: tuple[str, ...] = (
    "e.g.",
    "i.e.",
    "vs.",
    "approx.",
    "etc.",
    "Fig.",
    "No.",
    "Dr.",
    "St.",
    "Jr.",
    "Sr.",
    "cf.",
    "ca.",
    "spp.",
    "Inc.",
)


@dataclass(frozen=True)
class Settings:
    pdf_path: Path = DATA_DIR / "medical_diagnosis_manual.pdf"
    doc_name: str = DOC_NAME
    chroma_dir: Path = DATA_DIR / "chroma"
    cache_dir: Path = DATA_DIR / "cache"
    log_path: Path = DATA_DIR / "logs" / "ask.jsonl"
    scope: str = "slice"
    slice_ranges: tuple[PageRange, ...] = SLICE_RANGES
    excluded_ranges: tuple[PageRange, ...] = EXCLUDED_RANGES
    chunk_min_chars: int = 500  # spike step 6
    chunk_max_chars: int = 800  # spike step 6
    # Put "chapter > disease > section" in front of each chunk for the embedder and the re-ranker
    # (never in the quote). Measured 2026-11-29: top-1 16 to 18 of 25 (slice), 20 to 22 of 31 (full).
    context_prefix: bool = True
    abbreviations: tuple[str, ...] = ABBREVIATIONS
    top_k: int = 5
    # How many more passages are shown under the best one (0 turns them off). They are the next
    # hits in order, so the best one is still the answer; they are shown only when it passes the gate.
    alternates: int = 2
    # Calibrated 2026-11-26 (Phase 2 Task 10) with the author's rule: the highest cutoff that gives 0
    # false answers on the unanswerable questions. Their best distances start at 0.39 on both the
    # slice and the full book. Re-run `python -m app.eval --calibrate` if the index or questions change.
    cutoff: float = 0.38
    # The local re-ranker (Task 11). When the model is present, its score replaces the distance as
    # the "I don't know" gate. 1.75 is the midpoint between the highest score of an unanswerable
    # question (1.32) and the lowest score of a passing answer (2.17) on the 2026-11-26 questions;
    # `python -m app.eval --calibrate` shows the current numbers.
    rerank: bool = True
    rerank_model_dir: Path = DATA_DIR / "models" / "ms-marco-MiniLM-L-6-v2"
    rerank_cutoff: float = 1.75
    # An answer is refused when a question word found in at most this many chunks of the book is
    # missing from the passage (app/terms.py). -1 turns the check off.
    rare_chunks: int = 3
    # ...or when two question words found in at most this share of the chunks are missing from it.
    uncommon_share: float = 0.017
    # With the re-ranker on, merge the keyword search (BM25, app/keyword.py) into the vector search.
    hybrid: bool = True
    # Add the full term of an abbreviation in the question (app/abbreviations.py) when searching.
    expand: bool = True
    # Ask the configured OpenRouter model for one alternate wording before hybrid search.
    query_rewrite: bool = False
    # The optional model selector (Milestone 2, Task 12). "local" is Step A; "llm" sends the
    # question and the top chunks to OpenRouter. The key (OPENROUTER_API_KEY) is read from the
    # environment and never kept in Settings.
    selector: str = "local"
    llm_model: str = "anthropic/claude-haiku-5.5"
    llm_timeout_s: float = 20.0
    llm_max_tokens: int = 200
    llm_tool_choice: str = "force"  # "auto" for models that reject a forced tool call (Sonnet 5.5)
    llm_base_url: str = "https://openrouter.ai/api/v1"
    # The optional online reader (S1G, app/reader.py). "local" is the stored quote; "openrouter" sends
    # the question (planner) and then the question with up to `reader_pool` passages (reader) to
    # OpenRouter (`llm_base_url`). The key (OPENROUTER_API_KEY) is read from the environment and
    # never kept in Settings.
    reader: str = "local"
    reader_model: str = "google/gemini-3.1-flash-lite"
    reader_timeout_s: float = 30.0
    reader_max_tokens: int = 900
    reader_pool: int = 12  # passages the reader sees (measured at 12)
    reader_per_query: int = 6  # re-ranked passages kept per search query before merging
    cleanup_version: str = "1"  # raise it when the cleanup rules change
    embedder_name: str = "all-MiniLM-L6-v2"  # spike step 6
    chroma_batch_size: int = 500  # spike step 7: Chroma's limit is 5,461
    question_max_chars: int = 1000
    api_url: str = "http://127.0.0.1:8001"
    debug: bool = False


def load_settings(env: Mapping[str, str] | None = None) -> Settings:
    """Settings from the environment: CLINIC_SCOPE, CLINIC_DEBUG, CLINIC_RERANK (0 turns the
    re-ranker off), CLINIC_SELECTOR (local or llm), CLINIC_QUERY_REWRITE (1 enables the optional
    OpenRouter query rewrite), CLINIC_MODEL, CLINIC_TOOL_CHOICE (force or auto), CLINIC_READER
    (local or openrouter), CLINIC_READER_MODEL and CLINIC_API_URL.

    When `env` is not given the real environment is used, after loading `.env` from the
    repository root (values already set in the shell win). A given `env` never reads `.env`.
    """
    if env is None:
        load_dotenv(REPO_ROOT / ".env", override=False)
        env = os.environ
    scope = env.get("CLINIC_SCOPE", "slice")
    if scope not in SCOPES:
        raise ValueError(f"CLINIC_SCOPE must be 'slice' or 'full', not {scope!r}")
    selector = env.get("CLINIC_SELECTOR") or "local"
    if selector not in SELECTORS:
        raise ValueError(f"CLINIC_SELECTOR must be 'local' or 'llm', not {selector!r}")
    reader = env.get("CLINIC_READER") or "local"
    if reader not in READERS:
        raise ValueError(f"CLINIC_READER must be 'local' or 'openrouter', not {reader!r}")
    tool_choice = env.get("CLINIC_TOOL_CHOICE") or "force"
    if tool_choice not in TOOL_CHOICES:
        raise ValueError(f"CLINIC_TOOL_CHOICE must be 'force' or 'auto', not {tool_choice!r}")
    return Settings(
        scope=scope,
        debug=env.get("CLINIC_DEBUG") == "1",
        rerank=env.get("CLINIC_RERANK") != "0",
        selector=selector,
        query_rewrite=env.get("CLINIC_QUERY_REWRITE") == "1",
        llm_model=env.get("CLINIC_MODEL") or Settings.llm_model,
        llm_tool_choice=tool_choice,
        reader=reader,
        reader_model=env.get("CLINIC_READER_MODEL") or Settings.reader_model,
        api_url=env.get("CLINIC_API_URL") or Settings.api_url,
    )


def cache_path(settings: Settings) -> Path:
    """The raw-page cache for the active scope: one file per scope."""
    return settings.cache_dir / f"pages_{settings.scope}.jsonl"


def _indexes(ranges: tuple[PageRange, ...], page_count: int) -> set[int]:
    """0-based indexes for inclusive 1-based page ranges, cut off at the end of the book."""
    found: set[int] = set()
    for first, last in ranges:
        if first < 1 or last < first:
            raise ValueError(f"bad page range {(first, last)}: use 1 <= first <= last")
        found.update(range(first - 1, min(last, page_count)))
    return found


def page_indexes(settings: Settings, page_count: int) -> list[int]:
    """The 0-based page indexes to index: the scope's pages minus the excluded ranges."""
    if settings.scope == "full":
        wanted = set(range(page_count))
    else:
        wanted = _indexes(settings.slice_ranges, page_count)
    return sorted(wanted - _indexes(settings.excluded_ranges, page_count))


def pdf_sha256(path: Path) -> str:
    """The SHA-256 of the file as 64 hex characters."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while block := handle.read(HASH_READ_BYTES):
            digest.update(block)
    return digest.hexdigest()


def settings_hash(settings: Settings, pdf_hash: str) -> str:
    """First 8 hex characters of a SHA-256 over the settings that decide what is stored.

    The slice ranges count only in slice scope, so changing them leaves the full-book name alone.
    """
    parts: dict[str, object] = {
        "pdf_hash": pdf_hash,
        "chunk_min_chars": settings.chunk_min_chars,
        "chunk_max_chars": settings.chunk_max_chars,
        "context_prefix": settings.context_prefix,
        "cleanup_version": settings.cleanup_version,
        "abbreviations": list(settings.abbreviations),
        "embedder_name": settings.embedder_name,
        "excluded_ranges": [list(r) for r in settings.excluded_ranges],
    }
    if settings.scope == "slice":
        parts["slice_ranges"] = [list(r) for r in settings.slice_ranges]
    text = json.dumps(parts, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:HASH_LENGTH]


def collection_name(settings: Settings, pdf_hash: str) -> str:
    """The Chroma collection name: merck19_<scope>_<settings hash>."""
    return f"merck19_{settings.scope}_{settings_hash(settings, pdf_hash)}"
