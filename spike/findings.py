"""Phase 1, step 3 findings: table placeholders, the watermark, page references.

Throwaway measurement script. Run from the repository root:
    .venv/bin/python spike/findings.py

It prints counts and shapes only. The personal parts of the watermark (the
email address and the code) are read at run time to prove they are gone after
stripping and absent from tracked files and history. They are never printed.
"""

import json
import re
import statistics
import subprocess

from common import (
    CACHE_DIR,
    LABELS_PATH,
    REPO_ROOT,
    WATERMARK_CODE,
    WATERMARK_NOTICE,
    WATERMARK_PERSONAL,
    load_pages,
    strip_watermark,
)

PLACEHOLDER = re.compile(r"\[ ?Table (\d+-\d+)\. ?([^\]]*)\]")
FIGURE = re.compile(r"\[ ?Fig\. (\d+-\d+)\.")
CAPTION = re.compile(r"Table \d+-\d+\.")
REFERENCE = re.compile(r"\b[Pp]p?\. ?(\d{1,4})\b")
NAMED_REFERENCE = re.compile(
    r"[Ss]ee(?: also)? ([A-Z][A-Za-z' -]{5,40}?) on p\. ?(\d{1,4})\b"
)
INDEX_REGION_START = 3690
SKIPPED_DIRS = {".git", ".venv", "data", "__pycache__", ".ruff_cache", ".pytest_cache"}


def squash(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def tables_and_figures(pages: list[dict]) -> None:
    print("=== 1. tables")
    squashed = {p["index"]: squash(p["text"]) for p in pages}
    per_page = {i: PLACEHOLDER.findall(t) for i, t in squashed.items()}
    total = sum(len(found) for found in per_page.values())
    with_placeholder = sum(1 for found in per_page.values() if found)
    print(f"pages with a '[Table N-N. Title]' placeholder: {with_placeholder}")
    print(
        f"placeholders: {total}; distinct table ids: {len({i for f in per_page.values() for i, _ in f})}"
    )
    captions = sum(len(CAPTION.findall(t)) for t in squashed.values())
    print(
        f"'Table N-N.' captions anywhere: {captions} (all inside placeholders: {captions == total})"
    )
    figures = sum(len(FIGURE.findall(t)) for t in squashed.values())
    print(f"'[Fig. N-N. ...' placeholders (figures): {figures}")
    print(f"max placeholders on one page: {max(len(f) for f in per_page.values())}")
    stats = json.loads((CACHE_DIR / "page_stats.json").read_text())
    body = [s for s in stats if s["index"] < INDEX_REGION_START and s["chars"] >= 300]
    top = max(body, key=lambda s: s["digit_share"])
    print(
        f"highest digit share before the back-of-book index region: {top['digit_share']:.1%} (index {top['index']})"
    )
    labels = json.loads(LABELS_PATH.read_text())
    for name in ("table_pages", "dose_pages"):
        counts = [(i, len(per_page[i])) for i in labels[name]]
        print(f"author's {name}: (index, placeholders on page) {counts}")


def personal_values(pages: list[dict]) -> list[str]:
    """The email address and the code line of the watermark, read at run time."""
    lines = pages[0]["text"].split("\n")
    for k, line in enumerate(lines):
        found = WATERMARK_PERSONAL.match(line.strip())
        if found:
            return [found.group(1), lines[k - 1].strip()]
    return []


def watermark(pages: list[dict]) -> None:
    print("=== 2. watermark")
    complete = 0
    for p in pages:
        lines = p["text"].split("\n")
        for k in range(len(lines) - 2):
            if (
                WATERMARK_CODE.match(lines[k].strip())
                and WATERMARK_PERSONAL.match(lines[k + 1].strip())
                and lines[k + 2].strip() == WATERMARK_NOTICE
            ):
                complete += 1
                break
    print(
        f"pages with the code, personal-use and notice lines together: {complete} of {len(pages)}"
    )
    values = personal_values(pages)
    stripped = [strip_watermark(p["text"]) for p in pages]
    leftovers = sum(
        1
        for text in stripped
        if "meant for personal use" in text
        or WATERMARK_NOTICE in text
        or any(v in text for v in values)
    )
    print(
        f"pages that still show any watermark text or value after strip_watermark: {leftovers}"
    )
    removed = [len(p["text"]) - len(s) for p, s in zip(pages, stripped, strict=True)]
    print(f"characters removed per page: min {min(removed)}, max {max(removed)}")
    # Where the watermark must never appear: tracked files, history, other outputs.
    files = [
        path
        for path in REPO_ROOT.rglob("*")
        if path.is_file()
        and not (set(path.relative_to(REPO_ROOT).parts) & SKIPPED_DIRS)
    ]
    hits = [
        str(path.relative_to(REPO_ROOT))
        for path in files
        if any(v in path.read_text(errors="ignore") for v in values)
    ]
    print(
        f"files in the working tree (outside data/ and .venv/) containing the email or code: {len(hits)} {hits}"
    )
    outputs = [
        p
        for p in CACHE_DIR.glob("step*.txt")
        if any(v in p.read_text() for v in values)
    ]
    print(
        f"spike output logs (data/cache/spike/step*.txt) containing them: {len(outputs)}"
    )
    revs = subprocess.run(
        ["git", "rev-list", "--all"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    grep = subprocess.run(
        ["git", "grep", "-l", "-F", *[a for v in values for a in ("-e", v)], *revs],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    matches = [line for line in grep.stdout.splitlines() if line]
    print(
        f"git history: {len(revs)} commits searched, files containing them: {len(matches)}"
    )


def running_footer(pages: list[dict]) -> None:
    print("=== 4. running footer (observation for step 5)")
    title = "The Merck Manual of Diagnosis & Therapy, 19th Edition"
    stripped = [strip_watermark(p["text"]).split("\n") for p in pages]
    with_title = sum(1 for lines in stripped if title in lines)
    label_last = sum(
        1
        for p, lines in zip(pages, stripped, strict=True)
        if p["label"] in [x.strip() for x in lines[-4:]]
    )
    print(f"pages with the book-title footer line: {with_title} of {len(pages)}")
    print(
        f"pages whose page label appears among the last 4 lines after the watermark is stripped: {label_last}"
    )


def references(pages: list[dict]) -> None:
    print("=== 3. page references inside the text")
    squashed = {p["index"]: squash(p["text"]) for p in pages}
    total = sum(len(REFERENCE.findall(t)) for t in squashed.values())
    on_pages = sum(1 for t in squashed.values() if REFERENCE.search(t))
    print(
        f"'p. N' / 'pp. N' references: {total} on {on_pages} pages ({on_pages / len(pages):.0%} of pages)"
    )
    tops = {
        int(p["label"]): squash(p["text"][:220]).lower()
        for p in pages
        if p["label"].isdigit()
    }
    named = [
        (m.group(1).strip().lower(), int(m.group(2)))
        for t in squashed.values()
        for m in NAMED_REFERENCE.finditer(t)
    ]
    on_label = sum(1 for topic, n in named if topic in tops.get(n, ""))
    print(
        f"'See [also] TOPIC on p. N' references: {len(named)}; topic at the top of the page labelled N: {on_label}"
    )
    print(
        "check of the author's example, Fibromyalgia: text says p. 375, the topic starts at label 466 (offset 91)"
    )
    heading = [i for i, t in tops.items() if t.startswith("fibromyalgia")]
    print(f"  pages whose top starts with 'fibromyalgia': labels {heading}")
    by_zone: dict[str, list[int]] = {}
    for topic, n in named:
        found = [d for d in range(300) if topic in tops.get(n + d, "")]
        if found:
            zone = (
                "N<500"
                if n < 500
                else "500-1499"
                if n < 1500
                else "1500-2499"
                if n < 2500
                else "2500+"
            )
            by_zone.setdefault(zone, []).append(found[0])
    print(
        "offset (label minus printed N) to the first page whose top mentions the topic:"
    )
    for zone in ("N<500", "500-1499", "1500-2499", "2500+"):
        ds = by_zone.get(zone, [])
        if ds:
            print(
                f"  printed page {zone}: {len(ds)} references, median {statistics.median(ds)}, min {min(ds)}, max {max(ds)}"
            )


def main() -> int:
    pages = load_pages()
    tables_and_figures(pages)
    watermark(pages)
    running_footer(pages)
    references(pages)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
