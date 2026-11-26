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


def breaks_rule_b2(lines: list[str]) -> set[int]:
    """Rule B2: rule B plus two changes, found on the author's first two pages.

    1. A bullet list ends a paragraph: break after a bullet line when the next line
       is not a bullet and starts with a capital letter. A lowercase start means the
       bullet item wraps onto a second line (fixed 2026-11-22 on the page printed 1260).
    2. A sentence end breaks only if the line ended early, meaning the next word
       would have fitted on it. A full line that happens to end a sentence is not a
       paragraph end. The page width is the longest line on the page.
    """
    filled = [i for i, line in enumerate(lines) if line.strip()]
    if not filled:
        return set()
    width = max(len(lines[i].rstrip()) for i in filled)
    found: set[int] = set()
    for here, there in itertools.pairwise(filled):
        last, following = lines[here].rstrip(), lines[there].strip()
        fits = len(last) + 1 + len(following.split()[0]) <= width
        starts_new = following[0].isupper() or following.startswith(BULLET)
        sentence_break = SENTENCE_END.search(last) and starts_new and fits
        list_end = (
            last.startswith(BULLET)
            and not following.startswith(BULLET)
            and following[0].isupper()
        )
        if sentence_break or list_end:
            found.add(here)
    found.add(filled[-1])
    return found


def is_heading(line: str) -> bool:
    """A short line with no end punctuation that starts with a capital letter."""
    text = line.strip()
    return (
        len(text) <= 50
        and not text.endswith((".", "?", "!", ",", ";"))
        and text[0].isupper()
        and not text.startswith(BULLET)
    )


def breaks_rule_b3(lines: list[str]) -> set[int]:
    """Rule B3 (adopted by the author on 2026-11-23). Run it on the page's own lines.

    Rule B2 (list end, sentence end only when the line ended early) plus a heading
    rule: a sentence end followed by a heading always breaks, even when the line is
    nearly full. The lines must not have been through the hyphen join, which glues
    two lines into one and distorts the page width.
    """
    filled = [i for i, line in enumerate(lines) if line.strip()]
    if not filled:
        return set()
    width = max(len(lines[i].rstrip()) for i in filled)
    found: set[int] = set()
    for here, there in itertools.pairwise(filled):
        last, following = lines[here].rstrip(), lines[there].strip()
        gap = width - len(last) - 1 - len(following.split()[0])
        ends_sentence = SENTENCE_END.search(last)
        starts_new = following[0].isupper() or following.startswith(BULLET)
        sentence_break = ends_sentence and starts_new and gap >= 0
        list_end = (
            last.startswith(BULLET)
            and not following.startswith(BULLET)
            and following[0].isupper()
        )
        heading_break = ends_sentence and is_heading(following)
        if sentence_break or list_end or heading_break:
            found.add(here)
    found.add(filled[-1])
    return found


def suppressed_sentence_ends(lines: list[str], breaks: set[int]) -> list[int]:
    """Sentence ends followed by a capital where B2 did not break (the line was full)."""
    filled = [i for i, line in enumerate(lines) if line.strip()]
    spots = []
    for here, there in itertools.pairwise(filled):
        last, following = lines[here].rstrip(), lines[there].strip()
        if here not in breaks and SENTENCE_END.search(last) and following[0].isupper():
            spots.append(here)
    return spots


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
