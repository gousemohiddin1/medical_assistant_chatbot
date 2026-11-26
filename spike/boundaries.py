"""Phase 1, step 10 (part 1): where the front matter and the back-of-book index start and end.

Throwaway measurement script. Run from the repository root:
    .venv/bin/python spike/boundaries.py

Prints, per page, a few simple signals so the author can see the boundaries: dot leaders,
digit share, sentence ends and length. It judges nothing.
"""

import re
import sys

from cleanup import page_lines
from common import load_pages

LEADERS = re.compile(r"\.{4,}")
SENT = re.compile(r"[a-z]{3,}[.?!](?: |$)")


def signals(lines: list[str]) -> dict:
    text = " ".join(lines)
    chars = max(len(text), 1)
    return {
        "chars": len(text),
        "leaders": len(LEADERS.findall(text)),
        "digits": sum(ch.isdigit() for ch in text) / chars,
        "sentences": len(SENT.findall(text)),
        "words": len(text.split()),
    }


def main() -> int:
    pages = load_pages()
    rows = [(p["index"], p["label"], signals(page_lines(p))) for p in pages]
    lo, hi = int(sys.argv[1]), int(sys.argv[2])
    print("index label chars leaders digit% sentences")
    for i, label, s in rows[lo : hi + 1]:
        print(
            f"{i:5d} {label:>5} {s['chars']:5d} {s['leaders']:4d} {s['digits']:6.1%} {s['sentences']:4d}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
