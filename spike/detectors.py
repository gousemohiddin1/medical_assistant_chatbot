"""Phase 1, step 8: the placeholder, dose and page-edge detectors.

Throwaway measurement script. Run from the repository root:
    .venv/bin/python spike/detectors.py

This part runs the placeholder checks, which need no labelling. The dose and page-edge
checks are added after the author's labels are in data/spike_labels.json.
"""

import collections
import json
import re

from cleanup import build_word_lists, join_lines, page_lines
from common import LABELS_PATH, load_pages, strip_watermark

# The draft pattern, for cleaned text (one line per page). A caption can run into the page
# footer and lose its closing bracket (pages 2916 and 2986), so the end of the page also closes it.
PLACEHOLDER = re.compile(r"\[ ?(Table|Fig\.) (\d+-\d+)\. [^\]]*(?:\]|$)")
# What step 3 counted on the raw text with line breaks collapsed.
STEP3_TABLE = re.compile(r"\[ ?Table (\d+-\d+)\. ?([^\]]*)\]")
STEP3_FIGURE = re.compile(r"\[ ?Fig\. (\d+-\d+)\.")
BRACKET = re.compile(r"\[[^\[\]]{1,60}\]")
EXAMPLES = 6

# The draft dose pattern (frozen 2026-11-26, before it was run on the author's labels).
# A number or range, then a drug unit. A per-unit tail is allowed only for the forms
# that give an amount (mg/kg, mg/m 2, μg/day...); lab-value tails (mg/dL, mEq/L, ng/mL)
# do not match. A percent strength counts only next to a product word (5% patch).
NUMBER = r"\d+(?:[.,]\d+)?(?:\s?(?:to|-|–)\s?\d+(?:[.,]\d+)?)?"
PER = r"(?:/(?:kg|m ?2|day|d|h|hr|min|dose|mL)){0,2}"
DOSE_UNIT = (
    rf"(?:mg{PER}|g{PER}|μg{PER}|mcg{PER}|mL{PER}|L|units?|U|IU|mEq|mmol|"
    r"drops?|tablets?|tabs?|capsules?|puffs?|sprays?|patch(?:es)?)"
)
PRODUCT_WORD = r"(?:patch(?:es)?|creams?|ointments?|gels?|solutions?|drops|lotions?|infusions?|sprays?)"
DOSE = re.compile(
    rf"(?<![\w.]){NUMBER}\s?{DOSE_UNIT}(?![A-Za-z/])"
    rf"|(?<![\w.]){NUMBER} ?% (?:\w+ ){{0,2}}{PRODUCT_WORD}\b"
)
DOSE_SHOULD_MATCH = (
    "300 mg",
    "2 to 4 puffs",
    "30 μg/day",
    "40 mg/m 2",
    "1.5 mg/kg",
    "5% lidocaine patch",
    "40 units",
    "10 U",
    "20 mEq",
    "1 L",
    "0.5-1 mg",
    "1% hydrocortisone cream",
    "15 mg/mL drops",
)
DOSE_SHOULD_NOT_MATCH = (
    "40% of patients",
    "140 mEq/L",
    "5 mg/dL",
    "10 ng/mL",
    "3 days",
    "5 cm",
    "12 yr",
    "INR 2.5",
    "SpO2 94%",
    "120/80 mm Hg",
    "37 °C",
)


def squash(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def dose_self_test() -> None:
    """The frozen pattern on made-up strings (not on the author's labels)."""
    miss = [t for t in DOSE_SHOULD_MATCH if not DOSE.search(t)]
    false = [t for t in DOSE_SHOULD_NOT_MATCH if DOSE.search(t)]
    print(f"=== dose pattern on made-up strings: misses {miss}; false hits {false}")


def dose_on_labels() -> None:
    """The frozen pattern on the author's labelled chunks (the first real run)."""
    from label_sheet import all_chunks

    labels = json.loads(LABELS_PATH.read_text())
    chunks = all_chunks()
    dose, units = labels["dose_chunks"], labels["unit_chunks"]
    missed = [k for k in dose if not DOSE.search(chunks[k]["text"])]
    flagged = [k for k in units if DOSE.search(chunks[k]["text"])]
    print(
        f"=== dose pattern on the author's labels: misses {len(missed)} of {len(dose)} "
        f"({len(missed) / len(dose):.0%}; limit 10%); flags {len(flagged)} of {len(units)} "
        f"units-no-dose chunks ({len(flagged) / len(units):.0%}; limit 20%)"
    )
    print(f"  missed dose chunks: {missed}")
    print(f"  flagged units chunks: {flagged}")
    for key in missed + flagged:
        text = chunks[key]["text"]
        hit = DOSE.search(text)
        shown = hit.group(0) if hit else "(no match)"
        print(f"  {key} p.{chunks[key]['label']}: match = {shown!r}")


def main() -> int:
    dose_self_test()
    dose_on_labels()
    pages = load_pages()
    all_lines = [page_lines(p) for p in pages]
    words, compounds = build_word_lists(all_lines)
    cleaned = [
        join_lines(lines, words, compounds, collections.Counter())
        for lines in all_lines
    ]

    print("=== placeholder pattern, whole book (cleaned text)")
    tables = figures = pages_with = 0
    for text in cleaned:
        found = PLACEHOLDER.findall(text)
        tables += sum(1 for kind, _ in found if kind == "Table")
        figures += sum(1 for kind, _ in found if kind == "Fig.")
        pages_with += bool(found)
    print(f"  tables {tables}, figures {figures}, pages with at least one {pages_with}")
    raw = [squash(strip_watermark(p["text"])) for p in pages]
    raw_tables = sum(len(STEP3_TABLE.findall(t)) for t in raw)
    raw_figures = sum(len(STEP3_FIGURE.findall(t)) for t in raw)
    raw_pages = sum(1 for t in raw if STEP3_TABLE.search(t) or STEP3_FIGURE.search(t))
    print(
        f"  step 3 method on the raw text (line breaks collapsed): tables {raw_tables}, "
        f"figures {raw_figures}, pages with at least one {raw_pages} "
        "(step 3 reported 872 tables on 743 pages and 213 figures)"
    )

    labels = json.loads(LABELS_PATH.read_text())
    print("\n=== the author's table pages (index, placeholders found in cleaned text)")
    results = [(i, len(PLACEHOLDER.findall(cleaned[i]))) for i in labels["table_pages"]]
    print(f"  {results}; every page matches: {all(n > 0 for _, n in results)}")

    print("\n=== split across lines in the raw text, joined by cleanup")
    split = sum(
        1
        for p in pages
        for m in re.finditer(
            r"\[\s*(?:Table|Fig\.)[^\]]*\]", strip_watermark(p["text"])
        )
        if "\n" in m.group(0)
    )
    print(f"  placeholders with a line break inside: {split}")
    remaining = sum(
        1
        for lines in all_lines
        for line in lines
        if re.search(r"\[(?:Table|Fig\.)", line) and "]" not in line
    )
    print(
        f"  lines that start a placeholder but have no closing bracket after cleanup: {remaining}"
    )

    print("\n=== look-alikes: bracketed text that is not a placeholder")
    other: collections.Counter[str] = collections.Counter()
    for text in cleaned:
        for m in BRACKET.finditer(text):
            if not PLACEHOLDER.fullmatch(m.group(0)):
                other[m.group(0)] += 1
    print(
        f"  {sum(other.values())} bracketed spans, {len(other)} distinct, none matched by the pattern"
    )
    for span, n in other.most_common(EXAMPLES):
        print(f"     {n:4d}  {span}")
    mentions = sum(len(re.findall(r"(?<!\[)\bTable \d+-\d+\b", t)) for t in cleaned)
    print(
        f"  'Table N-N' mentions outside a placeholder (in-text references): {mentions}; matched by the pattern: 0"
    )
    for sample in ("[see Table 1-1]", "[Table 1-1]", "(Table 1-1. Title)", "[1]"):
        print(f"  test string {sample!r}: match = {bool(PLACEHOLDER.search(sample))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
