"""Shared helpers for the spike scripts (throwaway measurement code).

Imported by the other scripts in this folder, which are run from the
repository root, for example: .venv/bin/python spike/extraction.py
"""

import json
import random
import re
from pathlib import Path

from pypdf import PdfReader

REPO_ROOT = Path(__file__).resolve().parent.parent
PDF_PATH = REPO_ROOT / "data" / "medical_diagnosis_manual.pdf"
CACHE_DIR = REPO_ROOT / "data" / "cache" / "spike"
LABELS_PATH = REPO_ROOT / "data" / "spike_labels.json"
PAGES_CACHE = CACHE_DIR / "pages_raw.jsonl"

SAMPLE_SEED = 1
SAMPLE_SIZE = 40
ANCHOR_INDEXES = (0, 10, 20)

# A word split by a line break: "inflam-" at the end of a line, "mation" next.
HYPHEN_BREAK = re.compile(r"(\w)-\n([a-z])")
RUNS_OF_BLANKS = re.compile(r"[ \t]+")
# A table or figure placeholder, which pypdf splits across lines: "[", the caption, the title and "]".
PLACEHOLDER_SPAN = re.compile(r"\[\s*((?:Table|Fig\.) \d+-\d+\.[^\]]*?)\]")

# Every page ends with a watermark: a line holding only an email address, a code
# line, a personal-use line that repeats the address, and a notice line, then a blank line. Only the
# generic wording is written here. The email address and the code are never
# written in code, logs, eval files or commits.
WATERMARK_CODE = re.compile(r"^[A-Z]{8}\d[A-Z]$")
WATERMARK_PERSONAL = re.compile(
    r"^This file is meant for personal use by (\S+@\S+) only\.$"
)
WATERMARK_NOTICE = (
    "Sharing or publishing the contents in part or full is liable for legal action."
)


def open_reader() -> PdfReader:
    return PdfReader(PDF_PATH)


def draw_random_sample(page_count: int) -> list[int]:
    """The 40 random page indexes, in the order they were drawn."""
    return random.Random(SAMPLE_SEED).sample(range(page_count), SAMPLE_SIZE)


def sample_indexes(page_count: int) -> list[int]:
    """The random sample plus indexes 0, 10, 20 and the last page, sorted."""
    extra = {*ANCHOR_INDEXES, page_count - 1}
    return sorted(set(draw_random_sample(page_count)) | extra)


def join_placeholders(text: str) -> str:
    """Put each table or figure placeholder on one line: [Table N-N. Title]."""
    return PLACEHOLDER_SPAN.sub(
        lambda m: "[" + " ".join(m.group(1).split()) + "]", text
    )


def strip_watermark(raw: str) -> str:
    """Remove the watermark and the blank line after it.

    The watermark is a line holding only the email address, then the code line,
    the personal-use line and the notice line. The email line is removed only
    when it repeats the address in the personal-use line.
    """
    lines = raw.split("\n")
    kept: list[str] = []
    i = 0
    while i < len(lines):
        block = lines[i : i + 4]
        if len(block) == 4 and is_watermark_block(block):
            i += 4
        elif len(block) >= 3 and is_watermark_block(
            ["", *block[:3]], check_email=False
        ):
            i += 3
        else:
            kept.append(lines[i])
            i += 1
            continue
        if i < len(lines) and lines[i].strip() == "":
            i += 1
    return "\n".join(kept)


def is_watermark_block(block: list[str], check_email: bool = True) -> bool:
    """True for [email line, code line, personal-use line, notice line]."""
    personal = WATERMARK_PERSONAL.match(block[2].strip())
    if not (
        personal
        and WATERMARK_CODE.match(block[1].strip())
        and block[3].strip() == WATERMARK_NOTICE
    ):
        return False
    return not check_email or block[0].strip() == personal.group(1)


def draft_clean(raw: str) -> str:
    """Draft cleanup v0, for inspection only.

    It removes the watermark block, puts placeholders on one line, joins a word split by a hyphen at a line end when the next line starts
    in lowercase, and collapses runs of spaces. It does not join lines, does
    not normalize Unicode and does not touch paragraph breaks: steps 4 and 5
    of the spike decide those rules. It also joins real hyphens that happen to
    fall at a line end ("beta-" then "blocker"); step 5 is meant to find those.
    """
    joined = HYPHEN_BREAK.sub(r"\1\2", join_placeholders(strip_watermark(raw)))
    return RUNS_OF_BLANKS.sub(" ", joined)


def load_pages() -> list[dict]:
    """Every page as {"index", "label", "text"}, from a git-ignored cache.

    The cache holds the raw extracted text, watermark included, so it must stay
    under data/. It is built on first use (about three minutes).
    """
    if not PAGES_CACHE.exists():
        reader = open_reader()
        labels = list(reader.page_labels)
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        with PAGES_CACHE.open("w") as handle:
            for index, page in enumerate(reader.pages):
                text = page.extract_text() or ""
                row = {"index": index, "label": labels[index], "text": text}
                handle.write(json.dumps(row) + "\n")
    with PAGES_CACHE.open() as handle:
        return [json.loads(line) for line in handle]
