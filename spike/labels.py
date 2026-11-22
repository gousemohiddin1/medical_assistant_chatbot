"""Phase 1, step 2: page labels.

Throwaway measurement script (see "Phase 1: the spike" in the design).
Run from the repository root: .venv/bin/python spike/labels.py

It reads the label of every page, checks the anchor pages, shows how the
printed-page offset behaves across the book, and builds a tiny PDF with no
page labels to see what pypdf returns for one. "No labels" is detected by
looking for the /PageLabels key in the PDF catalog, not by the label values.
"""

import io
import re
import time
from collections import Counter
from pathlib import Path

from pypdf import PdfReader, PdfWriter

PDF_PATH = (
    Path(__file__).resolve().parent.parent / "data" / "medical_diagnosis_manual.pdf"
)
EXPECTED_PAGE_COUNT = 4114
ANCHORS = {0: "i", 10: "1", 20: "11"}
EXPECTED_LAST_LABEL = "4104"
ROMAN = re.compile(r"[ivxlcdm]+", re.IGNORECASE)


def has_page_labels(reader: PdfReader) -> bool:
    """True when the PDF catalog has a /PageLabels entry."""
    return "/PageLabels" in reader.trailer["/Root"]


def classify(label: str) -> str:
    if label == "":
        return "empty"
    if label.isdigit():
        return "decimal"
    if ROMAN.fullmatch(label):
        return "roman"
    return "other"


def offset_segments(labels: list[str]) -> list[tuple[int, int, int]]:
    """Runs of decimal labels with the same offset: (first, last, PDF page - label)."""
    segments: list[tuple[int, int, int]] = []
    for index, label in enumerate(labels):
        if not label.isdigit():
            continue
        offset = index + 1 - int(label)
        if segments and segments[-1][2] == offset and segments[-1][1] == index - 1:
            segments[-1] = (segments[-1][0], index, offset)
        else:
            segments.append((index, index, offset))
    return segments


def check_real_pdf() -> bool:
    reader = PdfReader(PDF_PATH)
    page_count = len(reader.pages)
    print(f"pages: {page_count} (expected {EXPECTED_PAGE_COUNT})")
    ok = page_count == EXPECTED_PAGE_COUNT

    started = time.perf_counter()
    labels = list(reader.page_labels)
    print(f"read {len(labels)} labels in {time.perf_counter() - started:.2f} s")
    print(f"/PageLabels key in the catalog: {has_page_labels(reader)}")

    print("anchors (0-based index -> label):")
    checks = {**ANCHORS, page_count - 1: EXPECTED_LAST_LABEL}
    for index, expected in checks.items():
        actual = labels[index]
        verdict = "ok" if actual == expected else "FAIL"
        print(f"  index {index}: label {actual!r}, expected {expected!r}: {verdict}")
        ok = ok and actual == expected

    kinds = Counter(classify(label) for label in labels)
    print(f"label kinds: {dict(kinds)}")
    others = [
        (i, label) for i, label in enumerate(labels) if classify(label) == "other"
    ]
    print(f"labels that are neither roman nor decimal (first 10): {others[:10]}")

    counts = Counter(labels)
    duplicates = sorted((label for label, n in counts.items() if n > 1), key=str)
    print(f"labels used by more than one page: {len(duplicates)}")
    print(f"  first 10: {duplicates[:10]}")

    print("decimal-label offset segments (first index, last index, PDF page - label):")
    for first, last, offset in offset_segments(labels):
        print(f"  indexes {first}..{last}: offset {offset} ({last - first + 1} pages)")
    return ok


def check_unlabelled_pdf() -> None:
    writer = PdfWriter()
    for _ in range(3):
        writer.add_blank_page(width=200, height=200)
    buffer = io.BytesIO()
    writer.write(buffer)
    buffer.seek(0)
    reader = PdfReader(buffer)
    print("unlabelled test PDF (3 blank pages, no /PageLabels):")
    print(f"  /PageLabels key in the catalog: {has_page_labels(reader)}")
    try:
        print(f"  page_labels returns: {list(reader.page_labels)}")
    except (KeyError, ValueError, TypeError) as error:
        print(f"  page_labels raises: {type(error).__name__}: {error}")


def main() -> int:
    ok = check_real_pdf()
    check_unlabelled_pdf()
    print(f"step 2 anchors and page count: {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
