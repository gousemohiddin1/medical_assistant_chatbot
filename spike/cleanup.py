"""Phase 1, step 5: cleanup rules, measured on the whole book.

Throwaway measurement script. Run from the repository root:
    .venv/bin/python spike/cleanup.py

Cleanup order (see docs/designs/spike_decisions.md section 5):
  1. strip the watermark and the page footer
  2. put each table or figure placeholder on one line
  3. work on the page's own lines (headings are found here, before any join)
  4. join split words (the book is its own dictionary), micro-unit lines, and the
     rest of the lines with a space
  5. collapse spaces, normalize Unicode
It prints counts and a few short examples. It judges nothing.
"""

import collections
import re
import unicodedata

from common import RUNS_OF_BLANKS, join_placeholders, load_pages, strip_watermark
from paragraphs import SENTENCE_END, strip_footer

PLACEHOLDER_LINE = re.compile(r"^\[(?:Table|Fig\.) \d+-\d+\.")
WORD = re.compile(r"[A-Za-z]+(?:-[A-Za-z]+)*")
LINE_END_HYPHEN = re.compile(r"([A-Za-z]+(?:-[A-Za-z]+)*)-$")
NEXT_START = re.compile(r"[a-z]+")
MICRO = "μ"
EXAMPLES = 4


def page_lines(page: dict) -> list[str]:
    """The page's own non-empty lines, watermark and footer removed, placeholders joined."""
    text = RUNS_OF_BLANKS.sub(" ", join_placeholders(strip_watermark(page["text"])))
    lines = strip_footer(text.split("\n"), page["label"])
    return [line.strip() for line in lines if line.strip()]


def split_candidates(lines: list[str]) -> list[tuple[int, str, str]]:
    """(index, head, tail) for each line that ends in a hyphen before a lowercase start."""
    found = []
    for i in range(len(lines) - 1):
        end = LINE_END_HYPHEN.search(lines[i])
        start = NEXT_START.match(lines[i + 1])
        if end and start:
            found.append((i, end.group(1), start.group(0)))
    return found


def build_word_lists(
    all_lines: list[list[str]],
) -> tuple[collections.Counter, collections.Counter]:
    """Plain words and hyphenated compounds seen in running text (lowercase counts).

    The last word of a line that ends in a split-word hyphen is left out: it is a
    fragment, not a word.
    """
    words: collections.Counter[str] = collections.Counter()
    compounds: collections.Counter[str] = collections.Counter()
    for lines in all_lines:
        fragments = {i for i, _, _ in split_candidates(lines)}
        for i, line in enumerate(lines):
            tokens = WORD.findall(line)
            if i in fragments and tokens:
                tokens = tokens[:-1]
            for token in tokens:
                (compounds if "-" in token else words)[token.lower()] += 1
    return words, compounds


def decide(head: str, tail: str, words, compounds) -> str:
    """'join' (drop the hyphen), 'keep' (keep the hyphen) or 'unknown' (kept by default:
    in this book most line-end hyphens are real, 148 of 172 unknown cases are two real words)."""
    glued = words[(head + tail).lower()]
    hyphenated = compounds[(head + "-" + tail).lower()]
    if glued and hyphenated:
        return "join" if glued >= hyphenated else "keep"
    if glued:
        return "join"
    if hyphenated:
        return "keep"
    return "unknown"


def join_lines(lines: list[str], words, compounds, tally) -> str:
    """Join the page's lines into one text with the three kinds of joins."""
    out: list[str] = []
    skip_space = False
    glue_next = ""
    for i, line in enumerate(lines):
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        piece = line
        end, start = LINE_END_HYPHEN.search(line), NEXT_START.match(nxt)
        if end and start:
            verdict = decide(end.group(1), start.group(0), words, compounds)
            tally[verdict] += 1
            if verdict in ("keep", "unknown"):
                glue_next = "keep"
            else:
                piece = line[:-1]
                glue_next = "join"
        if line == MICRO and nxt[:1].isalpha():
            tally["micro line joined"] += 1
            glue_next = "unit"
        if out and skip_space:
            out[-1] += piece
        else:
            out.append(piece)
        skip_space = glue_next in ("keep", "join", "unit")
        glue_next = ""
    return RUNS_OF_BLANKS.sub(" ", " ".join(out)).strip()


def main() -> int:
    pages = load_pages()
    all_lines = [page_lines(p) for p in pages]
    words, compounds = build_word_lists(all_lines)
    print(f"word list: {len(words)} plain words, {len(compounds)} hyphenated compounds")

    # 1. hyphen joins
    tally: collections.Counter[str] = collections.Counter()
    examples: dict[str, list[str]] = collections.defaultdict(list)
    for p, lines in zip(pages, all_lines, strict=True):
        for i, head, tail in split_candidates(lines):
            verdict = decide(head, tail, words, compounds)
            if len(examples[verdict]) < EXAMPLES:
                examples[verdict].append(f"p.{p['label']}: {head}- | {tail}")
    total = 0
    for p, lines in zip(pages, all_lines, strict=True):
        total += len(split_candidates(lines))
        join_lines(lines, words, compounds, tally)
    print(f"\n=== hyphen at a line end before a lowercase start: {total} cases")
    for verdict in ("join", "keep", "unknown"):
        n = tally[verdict]
        print(f"  {verdict:8} {n:6d} ({n / total:.1%})")
        for ex in examples[verdict]:
            print("      ", ex)
    print(
        f"  units: micro lines joined to the unit letters: {tally['micro line joined']}"
    )

    # 2. unit and superscript forms after cleanup
    cleaned = [
        join_lines(lines, words, compounds, collections.Counter())
        for lines in all_lines
    ]
    micro_ok = sum(len(re.findall(r"\d ?μg\b", t)) for t in cleaned)
    micro_split = sum(len(re.findall(r"μ g\b", t)) for t in cleaned)
    sup = sum(len(re.findall(r"mg/m 2", t)) for t in cleaned)
    print(
        f"\n=== units after cleanup: 'N μg' {micro_ok}; 'μ g' (still split) {micro_split}; 'mg/m 2' {sup}"
    )

    # 3. empty lines inside the page, and placeholders mid-sentence
    blank_pages = blank_mid = 0
    placeholders = mid = 0
    mid_examples: list[str] = []
    for p, text in zip(pages, (strip_watermark(p["text"]) for p in pages), strict=True):
        raw_lines = strip_footer(
            RUNS_OF_BLANKS.sub(" ", join_placeholders(text)).split("\n"), p["label"]
        )
        blanks = [i for i, line in enumerate(raw_lines) if not line.strip()]
        inner = [i for i in blanks if 0 < i < len(raw_lines) - 1]
        blank_pages += bool(inner)
        for i in inner:
            before = raw_lines[i - 1].strip()
            if before and not SENTENCE_END.search(before):
                blank_mid += 1
    for p, lines in zip(pages, all_lines, strict=True):
        for i, line in enumerate(lines):
            if PLACEHOLDER_LINE.match(line) and 0 < i < len(lines) - 1:
                placeholders += 1
                before, after = lines[i - 1], lines[i + 1]
                if not SENTENCE_END.search(before) and after[:1].islower():
                    mid += 1
                    if len(mid_examples) < EXAMPLES:
                        mid_examples.append(
                            f"p.{p['label']}: ...{before[-30:]} | {line[:30]}... | {after[:30]}..."
                        )
    print(
        f"\n=== blank lines inside a page: {blank_pages} pages have one; {blank_mid} follow a line that does not end a sentence"
    )
    print(
        f"=== placeholders with text above and below: {placeholders}; mid-sentence (no sentence end above, lowercase below): {mid}"
    )
    for ex in mid_examples:
        print("      ", ex)

    # 4. Unicode form
    changed: collections.Counter[str] = collections.Counter()
    pages_changed = 0
    for p in pages:
        text = strip_watermark(p["text"])
        if unicodedata.normalize("NFKC", text) != text:
            pages_changed += 1
        for ch in set(text):
            if unicodedata.normalize("NFKC", ch) != ch:
                changed[ch] += text.count(ch)
    nfc_pages = sum(
        1
        for p in pages
        if unicodedata.normalize("NFC", strip_watermark(p["text"]))
        != strip_watermark(p["text"])
    )
    print(
        f"\n=== Unicode: NFC changes {nfc_pages} pages; NFKC changes {pages_changed} pages"
    )
    for ch, n in changed.most_common(8):
        print(
            f"  U+{ord(ch):04X} {unicodedata.name(ch, '?')}: {n} uses, NFKC gives {unicodedata.normalize('NFKC', ch)!r}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
