"""The "chapter > disease > section" label of each chunk, used for searching and re-ranking only.

Many answer chunks never name what they are about: "Treatment is IV immune globulin 400 mg/kg
once/mo." sits under the heading "Hyper-IgM Syndrome", but cleanup joins the heading into the
running text, so the chunk that holds the answer can lose the name. This module finds the
headings in the raw page lines and works out, for each chunk, the chapter (from the page footer),
the disease (the last heading that is not a section name, carried over from earlier pages) and
the section (the last section heading since that disease began).

The label is put in front of the text that is embedded and re-ranked. It is never stored as part
of the chunk and never shown: the quote is always the stored chunk text.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from app.extract import BOOK_TITLE, CHAPTER_LINE, FOOTER_LINES_CHECKED, strip_watermark

MAX_HEADING_WORDS = 8
MAX_HEADING_CHARS = 70
MIN_TITLE_WORD = 4  # a lowercase word at least this long means the line is not a heading
# A heading line never ends like a sentence, a list item or a split word.
NOT_A_HEADING_END = (".", ",", ";", ":", "?", "!", ")", "]", "-")
SENTENCE_END = (".", "?", "!")
MAX_ALIAS_CHARS = 100  # the longest "(other name; other name)" line under a heading
LABEL_START_LENGTH = 60  # how much of a chunk is searched for in the page text
# A heading inside a chunk decides the chunk's label only when at least this many characters of
# the chunk follow it; otherwise the next chunk, which starts at the heading, takes it.
MIN_TEXT_AFTER_HEADING = 40

# The headings that name a part of a disease, not a disease. Any other heading starts a new
# topic and resets the section.
SECTION_NAMES = frozenset(
    {
        "Symptoms and Signs",
        "Etiology",
        "Prognosis",
        "Treatment",
        "Pathophysiology",
        "Diagnosis",
        "Classification",
        "Evaluation",
        "Epidemiology",
        "Procedure",
        "Overview",
        "Key Points",
        "Prevention",
        "Complications",
        "Screening",
        "Definition",
        "Indications",
        "Contraindications",
        "Technique",
    }
)


@dataclass
class ContextState:
    """What carries from one page to the next while pages are indexed in order."""

    disease: str = ""
    section: str = ""
    chapter: str = ""  # the footer chapter line of the previous page
    last_index: int | None = None  # the pdf_index of the previous page


def page_lines_without_watermark(raw_text: str) -> list[str]:
    """The raw lines of a page without the watermark and without blank lines at the end."""
    lines = strip_watermark(raw_text).split("\n")
    while lines and not lines[-1].strip():
        lines.pop()
    return lines


def page_body_lines(raw_text: str) -> list[str]:
    """The page's raw lines without the watermark and the running footer, blank lines kept.

    Leading spaces are kept too: a line that starts with a space is the rest of an italic word
    in the middle of a sentence, and that is how it is told apart from a heading.
    """
    lines = page_lines_without_watermark(raw_text)
    first_footer_line = max(len(lines) - FOOTER_LINES_CHECKED, 0)
    for position in range(first_footer_line, len(lines)):
        if lines[position].strip() == BOOK_TITLE:
            return lines[:position]
    return lines


def chapter_of(raw_text: str) -> str:
    """The "Chapter N. Title" line of the page footer, or "" when the page has none."""
    lines = page_lines_without_watermark(raw_text)
    for line in lines[max(len(lines) - FOOTER_LINES_CHECKED, 0) :]:
        if CHAPTER_LINE.match(line.strip()):
            return line.strip()
    return ""


def has_lowercase_long_word(line: str) -> bool:
    """True when a word of four or more letters starts in lowercase ("Targets include").

    The book's headings are in Title Case: only short words (and, of, for, with) stay lowercase.
    """
    for word in line.split():
        bare = word.strip("()[],;:&")
        if len(bare) >= MIN_TITLE_WORD and bare[0].islower():
            return True
    return False


def find_headings(lines: Sequence[str]) -> list[tuple[int, str]]:
    """(line number, text) of each heading: a short line that starts a new section.

    A heading starts with a capital letter and has no end punctuation, no bullet and at least one
    letter. The line before it ends a sentence, and the line after it starts with a capital letter
    or a bullet (a Diagnosis or Treatment heading is usually followed by a bullet list). That
    leaves out an italic word alone on a line in the middle of a sentence, a list item, a run-in
    label that ends in a colon, a line cut inside a bracket and a lone number or subscript. The
    first and last lines of the page are never headings, and a heading right after another
    heading is missed.
    """
    found: list[tuple[int, str]] = []
    for number in range(1, len(lines) - 1):
        raw = lines[number]
        line = raw.strip()
        if not line or raw != raw.lstrip():
            continue
        if not (len(line.split()) <= MAX_HEADING_WORDS and len(line) <= MAX_HEADING_CHARS):
            continue
        if not line[0].isupper() or line.endswith(NOT_A_HEADING_END) or line.startswith("•"):
            continue
        if not any(character.isalpha() for character in line):
            continue
        if line.count("(") > line.count(")"):  # a line cut inside a bracket: "Causes of ARDS (see"
            continue
        if has_lowercase_long_word(line):  # a sentence fragment, not a Title Case heading
            continue
        if not lines[number - 1].rstrip().endswith(SENTENCE_END):
            continue
        following = lines[number + 1]
        alias = ""
        if is_alias_line(following):
            # "Hemorrhoids" then "(Piles)": the title has a second line of other names.
            alias = following.strip()
            following = lines[number + 2] if number + 2 < len(lines) else ""
        if not (following[:1].isupper() or following.startswith("•")):
            continue
        found.append((number, f"{line} {alias}" if alias else line))
    return found


def is_alias_line(raw: str) -> bool:
    """True for a line of other names under a heading: "(Piles)" or "(Turista)".

    It starts in column 0 with a bracket, ends with the closing bracket and is short, so a
    sentence that begins with a bracket is not taken for one.
    """
    line = raw.strip()
    return (
        raw == raw.lstrip()
        and line.startswith("(")
        and line.endswith(")")
        and len(line) <= MAX_ALIAS_CHARS
    )


def heading_positions(text: str, headings: Sequence[tuple[int, str]]) -> list[tuple[int, str]]:
    """(offset, heading) for each heading, found in order in the cleaned page text.

    Cleanup joins the lines, so a heading appears in the text as its own words after a sentence
    end (or at the start) and before a capital letter or a bullet. A heading that cannot be found is left out.
    """
    found: list[tuple[int, str]] = []
    start = 0
    for _, heading in headings:
        words = r"\s+".join(re.escape(word) for word in heading.split())
        match = re.compile(rf"(?:(?<=[.?!] )|^){words}(?= [A-Z•])").search(text, start)
        if match:
            found.append((match.start(), heading))
            start = match.end()
    return found


def label_text(chapter: str, disease: str, section: str) -> str:
    """ "Chapter 126. Disorders > Hyper-IgM Syndrome > Treatment: ", or "" when nothing is known."""
    parts = [part for part in (chapter, disease, section) if part]
    return " > ".join(parts) + ": " if parts else ""


def labels_for_page(
    pdf_index: int,
    raw_text: str,
    text: str,
    pieces: Sequence[str],
    state: ContextState,
) -> list[str]:
    """The label of each chunk of one page, and the state for the next page.

    `text` is the cleaned page text and `pieces` are the chunks cut from it, in order. A chunk
    takes the disease and section in force at its end, counting a heading only when enough of the
    chunk follows it (`MIN_TEXT_AFTER_HEADING`). A page that does not follow the
    previous one (a gap between slice ranges), or that begins a new chapter, starts again with no
    disease or section.
    """
    chapter = chapter_of(raw_text)
    gap = state.last_index is not None and pdf_index != state.last_index + 1
    new_chapter = bool(chapter) and bool(state.chapter) and chapter != state.chapter
    if gap or new_chapter:
        state.disease, state.section = "", ""
    state.last_index = pdf_index
    state.chapter = chapter or state.chapter
    marks = heading_positions(text, find_headings(page_body_lines(raw_text)))
    labels: list[str] = []
    offset = 0
    for piece in pieces:
        found = text.find(piece[:LABEL_START_LENGTH], offset)
        offset = max(found, offset)
        end = offset + len(piece)
        while marks and (
            marks[0][0] <= offset or marks[0][0] + len(marks[0][1]) + MIN_TEXT_AFTER_HEADING <= end
        ):
            apply_heading(state, marks.pop(0)[1])
        labels.append(label_text(chapter, state.disease, state.section))
    for _, heading in marks:  # a heading after the last chunk starts still counts for the next page
        apply_heading(state, heading)
    return labels


def apply_heading(state: ContextState, heading: str) -> None:
    """A section heading sets the section; any other heading starts a new topic."""
    if heading in SECTION_NAMES:
        state.section = heading
    else:
        state.disease, state.section = heading, ""
