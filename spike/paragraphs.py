"""Phase 1, step 4: paragraph detection, rules A and B, on the inspection pages.

Throwaway measurement script. Run from the repository root:
    .venv/bin/python spike/paragraphs.py

Rule A: blank lines mark paragraph breaks.
Rule B: a line that ends a sentence, followed by a line that starts with a capital
letter or a bullet, marks a break. pypdf's default mode keeps no indentation, so
"indented" cannot be tested; layout mode is tried only if B needs indentation.

For each page it writes data/cache/spike/paragraphs_<index>.txt: the cleaned lines,
numbered, with a marker after each line where a rule breaks. The author checks the
markers against the page by eye and records the counts (see the template written to
data/cache/spike/paragraph_checks_template.json). The script judges nothing.
"""

import itertools
import json
import re

from common import CACHE_DIR, draft_clean, load_pages

BOOK_TITLE = "The Merck Manual of Diagnosis & Therapy, 19th Edition"
CHAPTER_LINE = re.compile(r"^Chapter \d+\. ")
SENTENCE_END = re.compile(r"[.?!][)\"'”]?$")
BULLET = "•"
FOOTER_LINES_CHECKED = 4
VIEW_WIDTH = 120


def strip_footer(lines: list[str], label: str) -> list[str]:
    """Drop the running footer (book title, chapter line, page label) at the end."""
    cut = len(lines) - FOOTER_LINES_CHECKED
    kept: list[str] = []
    for position, line in enumerate(lines):
        text = line.strip()
        is_footer = text == BOOK_TITLE or text == label or CHAPTER_LINE.match(text)
        if position >= cut and is_footer:
            continue
        kept.append(line)
    while kept and not kept[-1].strip():
        kept.pop()
    return kept


def breaks_rule_a(lines: list[str]) -> set[int]:
    """Positions i where a paragraph ends after lines[i]: a blank line follows."""
    return {
        i
        for i in range(len(lines) - 1)
        if lines[i].strip() and not lines[i + 1].strip()
    } | ({len(lines) - 1} if lines and lines[-1].strip() else set())


def breaks_rule_b(lines: list[str]) -> set[int]:
    """Positions i where a paragraph ends after lines[i], ignoring blank lines."""
    filled = [i for i, line in enumerate(lines) if line.strip()]
    found: set[int] = set()
    for here, there in itertools.pairwise(filled):
        ends_sentence = SENTENCE_END.search(lines[here].strip())
        next_text = lines[there].strip()
        starts_new = next_text[0].isupper() or next_text.startswith(BULLET)
        if ends_sentence and starts_new:
            found.add(here)
    if filled:
        found.add(filled[-1])
    return found


def view(lines: list[str], a: set[int], b: set[int]) -> str:
    rows = []
    for i, line in enumerate(lines):
        marks = ("  <A>" if i in a else "") + ("  <B>" if i in b else "")
        rows.append(f"{i:3d} | {line[:VIEW_WIDTH]}{marks}")
    return "\n".join(rows)


def main() -> int:
    groups = json.loads((CACHE_DIR / "inspection_pages.json").read_text())
    pages = {p["index"]: p for p in load_pages()}
    summary = []
    for group, indexes in groups.items():
        for index in indexes:
            page = pages[index]
            text = draft_clean(page["text"])
            lines = strip_footer(text.split("\n"), page["label"])
            a, b = breaks_rule_a(lines), breaks_rule_b(lines)
            blank = sum(1 for line in lines if not line.strip())
            header = (
                f"index {index} (label {page['label']}), group {group}\n"
                f"{len(lines)} lines after the watermark and footer are removed, "
                f"{blank} blank. Rule A: {len(a)} paragraphs. Rule B: {len(b)} paragraphs.\n"
                f"<A> and <B> mark the end of a paragraph under each rule.\n\n"
            )
            (CACHE_DIR / f"paragraphs_{index}.txt").write_text(
                header + view(lines, a, b)
            )
            summary.append(
                (index, page["label"], group, len(lines), blank, len(a), len(b))
            )
    print("index  label  lines  blank  A  B   group")
    for index, label, group, n, blank, na, nb in summary:
        print(f"{index:5d}  {label:>5}  {n:5d}  {blank:5d}  {na:2d}  {nb:2d}  {group}")
    template = [
        {
            "index": index,
            "rule_a": {"paragraphs": na, "wrong_splits": None, "wrong_merges": None},
            "rule_b": {"paragraphs": nb, "wrong_splits": None, "wrong_merges": None},
        }
        for index, _, _, _, _, na, nb in summary
    ]
    path = CACHE_DIR / "paragraph_checks_template.json"
    path.write_text(json.dumps(template, indent=2))
    pages_with_blanks = sum(1 for s in summary if s[4] > 0)
    print(
        f"\npages with at least one blank line: {pages_with_blanks} of {len(summary)}"
    )
    print(f"views: {CACHE_DIR}/paragraphs_<index>.txt; template: {path.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
