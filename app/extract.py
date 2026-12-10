"""Reading the PDF and cleaning each page's text.

Only this module imports pypdf. The cleanup order (Phase 1 step 5, spike_decisions.md):
  1. remove the watermark, then put each table or figure placeholder on one line
  2. keep the page's own lines and remove the running footer
  3. join the lines: split words, micro units and everything else
  4. collapse runs of spaces
The real watermark email and code never appear here: the patterns below describe its shape only.
"""

import collections
import json
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

from pypdf import PdfReader

BOOK_TITLE = "The Merck Manual of Diagnosis & Therapy, 19th Edition"
CHAPTER_LINE = re.compile(r"^Chapter \d+\. ")
FOOTER_LINES_CHECKED = 4
BARE_PAGE_NUMBER = re.compile(r"\d{1,4}|[ivxlcdm]{1,7}")

# The watermark: a line holding only an email address, a code line, a personal-use line that
# repeats the address, and a notice line, then a blank line.
WATERMARK_CODE = re.compile(r"^[A-Z]{8}\d[A-Z]$")
WATERMARK_PERSONAL = re.compile(r"^This file is meant for personal use by (\S+@\S+) only\.$")
WATERMARK_NOTICE = "Sharing or publishing the contents in part or full is liable for legal action."

RUNS_OF_BLANKS = re.compile(r"[ \t]+")
# pypdf splits a placeholder across lines: "[", the caption, the title and "]".
PLACEHOLDER_SPAN = re.compile(r"\[\s*((?:Table|Fig\.) \d+-\d+\.[^\]]*?)\]")
# A placeholder in text with line breaks collapsed. A caption cut off by the page footer has
# no closing bracket, so the end of the page closes it.
PLACEHOLDER = re.compile(r"\[ ?(Table|Fig\.) (\d+-\d+)\. ?([^\]]*?)(?:\]|$)")

# A split word: a line ends in a hyphen and the next line starts in lowercase.
WORD = re.compile(r"[A-Za-z]+(?:-[A-Za-z]+)*")
LINE_END_HYPHEN = re.compile(r"([A-Za-z]+(?:-[A-Za-z]+)*)-$")
NEXT_START = re.compile(r"[a-z]+")
MICRO = "μ"  # the book writes micro as the Greek mu, on a line of its own

# A dose: a number or range, then a drug unit. The per-unit tail is allowed only for forms
# that give an amount (mg/kg, mg/m 2, μg/day). Lab tails (mg/dL, mEq/L, ng/mL) do not match.
# A percent strength counts only before a product word (5% lidocaine patch).
NUMBER = r"\d+(?:[.,]\d+)?(?:\s?(?:to|-|–)\s?\d+(?:[.,]\d+)?)?"
PER = r"(?:/(?:kg|m ?2|day|d|h|hr|min|dose|mL)){0,2}"
DOSE_UNIT = (
    rf"(?:mg{PER}|g{PER}|μg{PER}|mcg{PER}|mL{PER}|L|units?{PER}|U{PER}|IU{PER}|mEq{PER}|mmol{PER}|"
    r"drops?|tablets?|tabs?|capsules?|puffs?|sprays?|patch(?:es)?)"
)
PRODUCT_WORD = (
    r"(?:patch(?:es)?|creams?|ointments?|gels?|solutions?|drops|lotions?|infusions?|sprays?)"
)
DOSE = re.compile(
    rf"(?<![\w.]){NUMBER}\s?{DOSE_UNIT}(?![A-Za-z/])"
    rf"|(?<![\w.]){NUMBER} ?% (?:\w+ ){{0,2}}{PRODUCT_WORD}\b"
)
# A number, or a range that has only its first number, at the very end of a chunk.
OPEN_NUMBER_END = re.compile(rf"(?<![\w.]){NUMBER}(?:\s?(?:to|-|–))?\s*$")
# "p. 375" or "pp. 375": the print book's page numbers, which are not this PDF's pages.
PRINT_REFERENCE = re.compile(r"\b[Pp]p?\. ?\d{1,4}\b")


@dataclass(frozen=True)
class Page:
    pdf_index: int  # 0-based
    label: str  # the printed page label, "" when the PDF has none
    raw_text: str
    failed: bool = False


@dataclass(frozen=True)
class Placeholder:
    kind: str  # "Table" or "Figure"
    id: str  # such as "171-4"
    title: str


@dataclass(frozen=True)
class WordLists:
    """Words and hyphenated compounds seen in the book's running text (lowercase counts).

    The hyphen rule uses them: a split word is joined only when the glued word is attested.
    """

    words: collections.Counter = field(default_factory=collections.Counter)
    compounds: collections.Counter = field(default_factory=collections.Counter)


def has_page_labels(reader: PdfReader) -> bool:
    """True when the PDF catalog has a /PageLabels entry.

    pypdf returns plain 1, 2, 3 labels for a PDF without labels, so "no labels" is detected by
    this key, not by the label values.
    """
    return "/PageLabels" in reader.trailer["/Root"]


def page_label(reader: PdfReader, index: int) -> str:
    """The printed label of page `index` ("i", "11"), or "" when the PDF has no labels."""
    if not has_page_labels(reader):
        return ""
    return reader.page_labels[index]


def page_count(pdf_path: Path) -> int:
    """The number of pages in the PDF."""
    return len(PdfReader(pdf_path).pages)


def read_pages(pdf_path: Path, indexes: Iterable[int]) -> Iterator[Page]:
    """Yield a Page for each index. A page that raises comes back failed, with empty text."""
    reader = PdfReader(pdf_path)
    for index in indexes:
        try:
            text = reader.pages[index].extract_text() or ""
            yield Page(index, page_label(reader, index), text)
        except Exception as error:  # noqa: BLE001 - pypdf raises many types; skip the page
            print(f"page {index} could not be read ({type(error).__name__}); skipped")
            yield Page(index, "", "", failed=True)


def is_watermark_block(block: list[str], check_email: bool = True) -> bool:
    """True for [email line, code line, personal-use line, notice line]."""
    personal = WATERMARK_PERSONAL.match(block[2].strip())
    if not (
        personal and WATERMARK_CODE.match(block[1].strip()) and block[3].strip() == WATERMARK_NOTICE
    ):
        return False
    return not check_email or block[0].strip() == personal.group(1)


def strip_watermark(raw: str) -> str:
    """Remove the watermark and the blank line after it.

    The email line is removed only when it repeats the address in the personal-use line. A
    page where the email line was cut off still loses the other three lines.
    """
    lines = raw.split("\n")
    kept: list[str] = []
    i = 0
    while i < len(lines):
        block = lines[i : i + 4]
        if len(block) == 4 and is_watermark_block(block):
            i += 4
        elif len(block) >= 3 and is_watermark_block(["", *block[:3]], check_email=False):
            i += 3
        else:
            kept.append(lines[i])
            i += 1
            continue
        if i < len(lines) and lines[i].strip() == "":
            i += 1
    return "\n".join(kept)


def strip_footer(lines: list[str], label: str) -> list[str]:
    """Drop the running footer (book title, chapter line, page label) at the end of a page.

    With no label to match, a final line that is only a page number is also dropped when the
    title or chapter line before it was removed (the neighbour-page snippet needs this).
    """
    cut = len(lines) - FOOTER_LINES_CHECKED
    kept: list[tuple[int, str]] = []
    removed_footer = False
    for position, line in enumerate(lines):
        text = line.strip()
        is_footer = text == BOOK_TITLE or (label and text == label) or CHAPTER_LINE.match(text)
        if position >= cut and is_footer:
            removed_footer = True
            continue
        kept.append((position, line))
    while kept and not kept[-1][1].strip():
        kept.pop()
    if not label and removed_footer and kept:
        position, line = kept[-1]
        if position >= cut and BARE_PAGE_NUMBER.fullmatch(line.strip()):
            kept.pop()
    return [line for _, line in kept]


def join_placeholders(text: str) -> str:
    """Put each closed table or figure placeholder on one line: [Table N-N. Title]."""
    return PLACEHOLDER_SPAN.sub(lambda m: "[" + " ".join(m.group(1).split()) + "]", text)


def page_lines(raw: str, label: str = "") -> list[str]:
    """The page's own non-empty lines: no watermark, no footer, placeholders on one line."""
    text = RUNS_OF_BLANKS.sub(" ", join_placeholders(strip_watermark(raw)))
    lines = strip_footer(text.split("\n"), label)
    return [line.strip() for line in lines if line.strip()]


def split_candidates(lines: list[str]) -> list[tuple[int, str, str]]:
    """(line index, head, tail) for each line that ends in a hyphen before a lowercase start."""
    found = []
    for i in range(len(lines) - 1):
        end = LINE_END_HYPHEN.search(lines[i])
        start = NEXT_START.match(lines[i + 1])
        if end and start:
            found.append((i, end.group(1), start.group(0)))
    return found


def build_word_lists(pages: Iterable[Page]) -> WordLists:
    """Count the words and compounds in the pages' running text, for the hyphen rule.

    The last word of a line that ends in a split-word hyphen is left out: it is a fragment.
    """
    words: collections.Counter[str] = collections.Counter()
    compounds: collections.Counter[str] = collections.Counter()
    for page in pages:
        if page.failed:
            continue
        lines = page_lines(page.raw_text, page.label)
        fragments = {i for i, _, _ in split_candidates(lines)}
        for i, line in enumerate(lines):
            tokens = WORD.findall(line)
            if i in fragments and tokens:
                tokens = tokens[:-1]
            for token in tokens:
                (compounds if "-" in token else words)[token.lower()] += 1
    return WordLists(words, compounds)


def hyphen_verdict(head: str, tail: str, word_lists: WordLists | None) -> str:
    """'join' drops the hyphen of a split word; 'keep' keeps it.

    Join only when the glued word is attested in the book and the hyphenated form is not (or
    is rarer). In this book 782 of 809 line-end hyphens are real, so the default is to keep.
    """
    if word_lists is None:
        return "keep"
    glued = word_lists.words[(head + tail).lower()]
    hyphenated = word_lists.compounds[(head + "-" + tail).lower()]
    return "join" if glued and glued >= hyphenated else "keep"


def join_lines(lines: list[str], word_lists: WordLists | None = None) -> str:
    """Join a page's lines into one text: split words, micro units, then a space."""
    out: list[str] = []
    glue = False  # the next line attaches to the last one with no space
    for i, line in enumerate(lines):
        following = lines[i + 1] if i + 1 < len(lines) else ""
        piece, glue_next = line, False
        end, start = LINE_END_HYPHEN.search(line), NEXT_START.match(following)
        if end and start:
            glue_next = True
            if hyphen_verdict(end.group(1), start.group(0), word_lists) == "join":
                piece = line[:-1]
        if line == MICRO and following[:1].isalpha():
            glue_next = True
        if out and glue:
            out[-1] += piece
        else:
            out.append(piece)
        glue = glue_next
    return RUNS_OF_BLANKS.sub(" ", " ".join(out)).strip()


def clean_text(raw: str, label: str = "", word_lists: WordLists | None = None) -> str:
    """The cleaned text of one page. Without word lists no hyphen is ever dropped."""
    return join_lines(page_lines(raw, label), word_lists)


def find_placeholders(text: str) -> list[Placeholder]:
    """Every table or figure placeholder in the text, including one cut off at a page end."""
    collapsed = " ".join(text.split())
    return [
        Placeholder("Table" if kind == "Table" else "Figure", number, title.strip())
        for kind, number, title in PLACEHOLDER.findall(collapsed)
    ]


def contains_dose(text: str) -> bool:
    """True when the text holds a number with a drug unit (the frozen spike pattern)."""
    return bool(DOSE.search(text))


def ends_in_open_number(text: str) -> bool:
    """True when the text ends on a number that has no unit yet: "dexamethasone 2 to".

    A dose cut by a page break loses its unit (and often the upper end of its range) to the next
    page, so `contains_dose` cannot see it in the chunk. Only meaningful for a chunk that may
    continue on the next page.
    """
    return bool(OPEN_NUMBER_END.search(text))


def has_print_references(text: str) -> bool:
    """True when the text refers to a print-book page, such as 'see p. 375'."""
    return bool(PRINT_REFERENCE.search(text))


def page_edge_flags(chunk_text: str, first_on_page: bool, last_on_page: bool) -> tuple[bool, bool]:
    """(continues_prev, continues_next): a guess that the passage crosses the page break.

    The first chunk on a page continues from the previous page when it starts in lowercase.
    The last chunk continues onto the next page when it does not end with . ? or !.
    In the spike's check (40 page breaks) the rule was right on 20 of 21 flags and caught 20
    of the 22 real cuts.
    """
    text = chunk_text.strip()
    if not text:
        return False, False
    return (first_on_page and text[0].islower(), last_on_page and text[-1] not in ".?!")


def load_cache(path: Path) -> dict[int, str]:
    """Raw page text by pdf_index from a raw-page cache file; {} when the file is missing."""
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as handle:
        rows = (json.loads(line) for line in handle if line.strip())
        return {row["pdf_index"]: row["text"] for row in rows}
