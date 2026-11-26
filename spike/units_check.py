"""Phase 1, step 5 input: how micro-units (µg, mcg) come out of extraction.

Throwaway measurement script. Run from the repository root:
    .venv/bin/python spike/units_check.py
Prints counts, code points and short contexts only.
"""

import collections
import re
import unicodedata

from common import load_pages, strip_watermark

MICRO = {"µ": "U+00B5 micro sign", "μ": "U+03BC Greek mu"}
UNIT_AFTER = re.compile(r"(?<![A-Za-z])(?:[µμu]|mc)\s?g\b")
CONTEXT = 24
EXAMPLES = 3


def main() -> int:
    pages = load_pages()
    codes: collections.Counter[str] = collections.Counter()
    forms: collections.Counter[str] = collections.Counter()
    pages_with: dict[str, set[int]] = collections.defaultdict(set)
    examples: dict[str, list[str]] = collections.defaultdict(list)
    for page in pages:
        text = strip_watermark(page["text"])
        for ch in text:
            if ch in MICRO:
                codes[MICRO[ch]] += 1
        for m in UNIT_AFTER.finditer(text):
            form = m.group(0).replace("\n", "<newline>").replace(" ", "<space>")
            form = " ".join(f"U+{ord(c):04X}" if ord(c) > 127 else c for c in form)
            forms[form] += 1
            pages_with[form].add(page["index"])
            if len(examples[form]) < EXAMPLES:
                a, b = max(0, m.start() - CONTEXT), m.end() + CONTEXT
                examples[form].append(
                    f"p.{page['label']}: ...{text[a:b].replace(chr(10), '|')}..."
                )
    print("micro characters in the whole book:", dict(codes) or "none")
    print("\nunit spellings (micro/u/mc + g):")
    for form, n in forms.most_common():
        print(f"  {form:<28} {n:5d} uses on {len(pages_with[form])} pages")
        for ex in examples[form]:
            print("      ", ex)
    odd = collections.Counter(
        c
        for p in pages
        for c in strip_watermark(p["text"])
        if unicodedata.category(c) in ("So", "Sk", "Co", "Cn") or c == "�"
    )
    print("\nother symbol/private/unknown characters:", odd.most_common(10))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
