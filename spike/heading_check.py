"""Read-only: how many chunks straddle a heading, and can headings be found reliably?

The raw page text keeps headings on their own short lines ("Hyper-IgM Syndrome", "Treatment");
cleanup then joins every line into running text, so a chunk can hold the end of one section and
the start of the next. This script:

1. finds heading lines in the raw text with a simple rule (see `find_headings`);
2. builds the slice's real chunks with the app's own code;
3. counts chunks that contain a heading in the middle (at least MIN_SIDE characters on each side).

It prints the numbers, the most common headings and a random sample of detected headings with
their neighbouring lines, so precision can be judged by eye. Nothing is written.

Run: .venv/bin/python spike/heading_check.py [--scope slice|full] [--sample 40]
"""

import argparse
import dataclasses
import os
import random
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import load_settings, page_indexes, pdf_sha256
from app.extract import build_word_lists, page_count, read_pages
from app.index import build_chunks

MAX_WORDS = 8
MAX_CHARS = 70
MIN_SIDE = 40  # characters of text before and after a heading inside a chunk
SENTENCE_END = (".", "?", "!")
NOT_A_HEADING_END = (".", ",", ";", ":", "?", "!", ")", "]", "-")
FOOTER_START = "The Merck Manual of Diagnosis"


def page_lines(raw_text):
    """The page's lines without the running footer (book title, chapter line, page label)."""
    lines = raw_text.split("\n")
    for number, line in enumerate(lines):
        if line.startswith(FOOTER_START):
            return lines[:number]
    return lines


def find_headings(lines):
    """Short lines that start a new section: a capital letter, no end punctuation, a sentence end
    on the line before, and a capital letter at the start of the line after.

    These tests leave out italic words that sit alone on a line in the middle of a sentence (the
    line before does not end a sentence), bullets, lead-in labels that end in a colon, and lone
    digits or subscripts.
    """
    found = []
    for number in range(1, len(lines) - 1):
        line = lines[number].strip()
        if not line or lines[number] != lines[number].lstrip():
            continue
        words = line.split()
        if not (1 <= len(words) <= MAX_WORDS and len(line) <= MAX_CHARS):
            continue
        if not line[0].isupper() or line.endswith(NOT_A_HEADING_END) or line.startswith("•"):
            continue
        if not any(c.isalpha() for c in line):
            continue
        before = lines[number - 1].rstrip()
        after = lines[number + 1]
        if not before.endswith(SENTENCE_END):
            continue
        if not after[:1].isupper():
            continue
        found.append((number, line))
    return found


def straddle(chunk_text, heading):
    """True when the heading sits inside the chunk with enough text on both sides."""
    pattern = r"(?<=[.?!] )" + r"\s+".join(re.escape(w) for w in heading.split()) + r"(?= [A-Z])"
    for match in re.finditer(pattern, chunk_text):
        if match.start() >= MIN_SIDE and len(chunk_text) - match.end() >= MIN_SIDE:
            return True
    return False


def starts_with(chunk_text, heading):
    return chunk_text.startswith(heading + " ")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scope", choices=("slice", "full"), default="slice")
    parser.add_argument("--sample", type=int, default=40)
    args = parser.parse_args()
    os.environ["CLINIC_SCOPE"] = args.scope
    settings = dataclasses.replace(load_settings(), scope=args.scope)
    pdf = settings.pdf_path
    pages = [p for p in read_pages(pdf, page_indexes(settings, page_count(pdf))) if not p.failed]
    word_lists = build_word_lists(pages)
    pdf_hash = pdf_sha256(pdf)

    headings_found, chunk_total, straddling, starting = 0, 0, 0, 0
    per_chunk = Counter()
    names = Counter()
    sample_pool = []
    straddle_ids = []
    for page in pages:
        lines = page_lines(page.raw_text)
        headings = find_headings(lines)
        headings_found += len(headings)
        for number, text in headings:
            names[text] += 1
            sample_pool.append(
                (page.pdf_index + 1, lines[number - 1][-50:], text, lines[number + 1][:50])
            )
        for chunk in build_chunks(page, pdf_hash, settings, word_lists):
            chunk_total += 1
            inside = [h for _, h in headings if straddle(chunk.text, h)]
            per_chunk[len(inside)] += 1
            if inside:
                straddling += 1
                straddle_ids.append((page.pdf_index + 1, chunk.chunk_no, inside))
            if any(starts_with(chunk.text, h) for _, h in headings):
                starting += 1

    print(f"scope {args.scope}: {len(pages)} pages, {chunk_total} chunks")
    print(f"headings found: {headings_found} ({headings_found / len(pages):.1f} per page)")
    print(
        f"chunks with a heading in the middle: {straddling} "
        f"({100 * straddling / chunk_total:.1f}%); chunks that start at a heading: {starting} "
        f"({100 * starting / chunk_total:.1f}%)"
    )
    print(f"chunks by number of headings inside: {dict(sorted(per_chunk.items()))}")
    print("\nmost common headings:")
    for text, count in names.most_common(25):
        print(f"  {count:4d}  {text}")
    print("\nstraddling chunks that the by-eye look flagged (PDF page, chunk no):")
    for page, number, inside in straddle_ids:
        if page in (1247, 2077):
            print(f"  p.{page} chunk {number}: {inside}")
    print(
        f"\nrandom sample of {args.sample} detected headings (page | line before | HEADING | line after):"
    )
    random.seed(1)
    for page, before, text, after in random.sample(sample_pool, min(args.sample, len(sample_pool))):
        print(f"  p.{page} | ...{before!r} | {text!r} | {after!r}...")


if __name__ == "__main__":
    main()
