"""Phase 1, step 3: extraction on the sample pages.

Throwaway measurement script (see "Phase 1: the spike" in the design).
Run from the repository root: .venv/bin/python spike/extraction.py

It reads the sample pages with pypdf's default extraction mode, counts empty
pages and times extraction. It then scans the whole book (page length and share
of digits per page) to pick the inspection pages, and writes raw and draft-
cleaned text for those pages to data/cache/spike/ for reading by eye.
"""

import json
import platform
import statistics
import sys
import time

import pypdf
from common import (
    CACHE_DIR,
    LABELS_PATH,
    PDF_PATH,
    draft_clean,
    draw_random_sample,
    open_reader,
    sample_indexes,
)

NEAR_EMPTY_CHARS = 100
MIN_CHARS_FOR_DIGIT_RANKING = 300
DIGIT_PAGES_WANTED = 5
RANDOM_INSPECTION_PAGES = 10


def extract_page(reader: pypdf.PdfReader, index: int) -> tuple[str, bool]:
    """Extract one page with the default mode. Returns (text, failed)."""
    try:
        return reader.pages[index].extract_text() or "", False
    except Exception as error:  # noqa: BLE001 - any failure is recorded, not fatal
        print(f"  page index {index} failed: {type(error).__name__}: {error}")
        return "", True


def non_space_chars(text: str) -> int:
    return sum(1 for ch in text if not ch.isspace())


def digit_share(text: str) -> float:
    total = non_space_chars(text)
    return sum(ch.isdigit() for ch in text) / total if total else 0.0


def measure_sample(reader: pypdf.PdfReader, indexes: list[int]) -> bool:
    print(f"sample pages: {len(indexes)} (random 40 plus anchors, de-duplicated)")
    seconds: list[float] = []
    empty: list[int] = []
    near_empty: list[int] = []
    failed: list[int] = []
    for index in indexes:
        started = time.perf_counter()
        text, did_fail = extract_page(reader, index)
        seconds.append(time.perf_counter() - started)
        chars = non_space_chars(text)
        if did_fail:
            failed.append(index)
        if chars == 0:
            empty.append(index)
        elif chars < NEAR_EMPTY_CHARS:
            near_empty.append(index)
    print(
        f"  seconds per page: mean {statistics.mean(seconds):.3f}, "
        f"median {statistics.median(seconds):.3f}, max {max(seconds):.3f}"
    )
    print(f"  empty pages: {len(empty)} {empty}")
    print(
        f"  near-empty pages (under {NEAR_EMPTY_CHARS} non-space chars): "
        f"{len(near_empty)} {near_empty}"
    )
    print(f"  failed pages: {len(failed)} {failed}")
    return not empty and not failed


def scan_book(reader: pypdf.PdfReader) -> list[dict]:
    labels = list(reader.page_labels)
    count = len(reader.pages)
    print(f"scanning all {count} pages (default mode) ...")
    stats: list[dict] = []
    started = time.perf_counter()
    for index in range(count):
        text, did_fail = extract_page(reader, index)
        stats.append(
            {
                "index": index,
                "label": labels[index],
                "chars": non_space_chars(text),
                "digit_share": round(digit_share(text), 4),
                "failed": did_fail,
            }
        )
        if (index + 1) % 1000 == 0:
            print(
                f"  {index + 1} pages, {time.perf_counter() - started:.0f} s",
                file=sys.stderr,
            )
    elapsed = time.perf_counter() - started
    print(f"  whole book: {elapsed:.1f} s, {elapsed / count:.3f} s per page")
    empty = [s["index"] for s in stats if s["chars"] == 0]
    near = [s["index"] for s in stats if 0 < s["chars"] < NEAR_EMPTY_CHARS]
    failed = [s["index"] for s in stats if s["failed"]]
    print(f"  empty pages: {len(empty)} {empty[:20]}")
    print(f"  near-empty pages: {len(near)} {near[:20]}")
    print(f"  failed pages: {len(failed)} {failed[:20]}")
    return stats


def pick_inspection_pages(
    reader: pypdf.PdfReader, stats: list[dict]
) -> dict[str, list[int]]:
    count = len(reader.pages)
    random_pages = draw_random_sample(count)[:RANDOM_INSPECTION_PAGES]
    ranked = sorted(
        (s for s in stats if s["chars"] >= MIN_CHARS_FOR_DIGIT_RANKING),
        key=lambda s: s["digit_share"],
        reverse=True,
    )
    print(
        "highest share of digits (pages with at least "
        f"{MIN_CHARS_FOR_DIGIT_RANKING} non-space chars), top 15:"
    )
    for s in ranked[:15]:
        print(
            f"  index {s['index']} (label {s['label']!r}): "
            f"{s['digit_share']:.1%} digits, {s['chars']} chars"
        )
    groups = {
        "random_first_10_drawn": random_pages,
        "dosing_pages_by_author": [],
        "table_pages_by_author": [],
    }
    if LABELS_PATH.exists():
        labels = json.loads(LABELS_PATH.read_text())
        groups["dosing_pages_by_author"] = list(labels.get("dose_pages", []))
        groups["table_pages_by_author"] = list(labels.get("table_pages", []))
    return groups


def write_inspection_text(
    reader: pypdf.PdfReader, groups: dict[str, list[int]]
) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    written: set[int] = set()
    for pages in groups.values():
        for index in pages:
            if index in written:
                continue
            raw, _ = extract_page(reader, index)
            (CACHE_DIR / f"raw_{index}.txt").write_text(raw)
            (CACHE_DIR / f"clean_{index}.txt").write_text(draft_clean(raw))
            written.add(index)
    summary = {name: pages for name, pages in groups.items()}
    (CACHE_DIR / "inspection_pages.json").write_text(json.dumps(summary, indent=2))
    print(f"wrote raw and draft-cleaned text for {len(written)} pages to {CACHE_DIR}")
    for name, pages in groups.items():
        print(f"  {name}: {pages}")


def main() -> int:
    print(
        f"python {platform.python_version()}, pypdf {pypdf.__version__}, "
        "extraction mode: default (extract_text() with no arguments)"
    )
    print(f"pdf: {PDF_PATH.name}")
    reader = open_reader()
    count = len(reader.pages)
    indexes = sample_indexes(count)
    ok = measure_sample(reader, indexes)
    stats_path = CACHE_DIR / "page_stats.json"
    if stats_path.exists():
        print("whole-book scan: reusing page_stats.json from the earlier run")
        stats = json.loads(stats_path.read_text())
    else:
        stats = scan_book(reader)
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        stats_path.write_text(json.dumps(stats))
    groups = pick_inspection_pages(reader, stats)
    write_inspection_text(reader, groups)
    print(
        f"step 3 pass criterion (no empty pages in the sample): "
        f"{'PASS' if ok else 'FAIL'}"
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
