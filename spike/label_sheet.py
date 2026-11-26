"""Phase 1, step 8: a labelling sheet for the dose check.

Throwaway helper. Run from the repository root:
    .venv/bin/python spike/label_sheet.py sheet
    .venv/bin/python spike/label_sheet.py more
    .venv/bin/python spike/label_sheet.py record --dose L001 L004 --units L052
    .venv/bin/python spike/label_sheet.py record --add --dose L070 --units L080

"sheet" writes data/cache/spike/label_sheet.txt (git-ignored): the chunks of the author's
five dosing pages, then 40 random body chunks that have a number followed by a letter or
a percent sign. The candidates are chosen WITHOUT the dose pattern under test. The author
reads each chunk and marks it: dose (a quantity of a drug to give), units (a number and a
unit but no dose: a fluid volume, a nutrient amount, a lab value) or neither.
"more" adds candidates (numbered on from the last sheet) to label_sheet_more.txt: chunks from
the pages next to the dosing pages and more random body chunks, again chosen without the dose
pattern. "record --add" merges new marks with the recorded ones.
"record" stores the marks in data/spike_labels.json as chunk ids ("<page index>:<n>")
under dose_chunks and unit_chunks, with no book text, and lists every chunk it showed.
"""

import argparse
import collections
import json
import random
import re

from chunker import chunk_page
from cleanup import build_word_lists, join_lines, page_lines
from common import CACHE_DIR, LABELS_PATH, load_pages

SHEET_PATH = CACHE_DIR / "label_sheet.txt"
BODY_LIMIT = 3600
RANDOM_CHUNKS = 40
SEED = 8
NEAR_MORE = 30
RANDOM_MORE = 40
IDS_PATH = CACHE_DIR / "label_sheet_ids.json"
BROAD_UNIT = re.compile(r"\d\s?(?:[A-Za-zμ%°]|μ)")


def all_chunks() -> dict[str, dict]:
    pages = load_pages()
    lines = [page_lines(p) for p in pages]
    words, compounds = build_word_lists(lines)
    chunks: dict[str, dict] = {}
    for i, p in enumerate(pages):
        label = p["label"]
        if not label.isdigit() or int(label) >= BODY_LIMIT:
            continue
        text = join_lines(lines[i], words, compounds, collections.Counter())
        for n, chunk in enumerate(chunk_page(text, 800) if text else []):
            chunks[f"{i}:{n}"] = {"text": chunk["text"], "label": label, "page": i}
    return chunks


def pick(chunks: dict[str, dict], dose_pages: list[int]) -> list[tuple[str, str]]:
    first = [k for k, c in chunks.items() if c["page"] in dose_pages]
    pool = [
        k
        for k, c in chunks.items()
        if c["page"] not in dose_pages and BROAD_UNIT.search(c["text"])
    ]
    second = random.Random(SEED).sample(pool, RANDOM_CHUNKS)
    return [("dose pages", k) for k in first] + [("random", k) for k in second]


def sheet() -> None:
    chunks = all_chunks()
    labels = json.loads(LABELS_PATH.read_text())
    picked = pick(chunks, labels["dose_pages"])
    ids = {}
    lines = [
        "Mark each chunk: D = contains a dose, U = a number and unit but no dose, - = neither.",
        "Answer with the L numbers, for example: dose L001 L004; units L052.",
        "",
    ]
    for n, (group, key) in enumerate(picked, start=1):
        ids[f"L{n:03d}"] = key
        c = chunks[key]
        lines += [f"L{n:03d} [{group}] printed p.{c['label']}", c["text"], ""]
    SHEET_PATH.write_text("\n".join(lines))
    (CACHE_DIR / "label_sheet_ids.json").write_text(json.dumps(ids, indent=1))
    print(f"{len(picked)} chunks written to {SHEET_PATH}")


def more(near_count: int, random_count: int) -> None:
    chunks = all_chunks()
    labels = json.loads(LABELS_PATH.read_text())
    ids = json.loads(IDS_PATH.read_text())
    used = set(ids.values())
    near = {p + d for p in labels["dose_pages"] for d in (-2, -1, 1, 2)} - set(
        labels["dose_pages"]
    )
    rng = random.Random(SEED + 1 + len(ids))
    near_pool = [
        k
        for k, c in chunks.items()
        if c["page"] in near and BROAD_UNIT.search(c["text"]) and k not in used
    ]
    far_pool = [
        k
        for k, c in chunks.items()
        if c["page"] not in near
        and c["page"] not in labels["dose_pages"]
        and BROAD_UNIT.search(c["text"])
        and k not in used
    ]
    picked = [("next to dose pages", k) for k in rng.sample(near_pool, near_count)]
    picked += [("random", k) for k in rng.sample(far_pool, random_count)]
    start = len(ids) + 1
    lines = [
        "More chunks. Same marks: dose / units / neither, with the same labelling rules.",
        "",
    ]
    for n, (group, key) in enumerate(picked, start=start):
        ids[f"L{n:03d}"] = key
        c = chunks[key]
        lines += [f"L{n:03d} [{group}] printed p.{c['label']}", c["text"], ""]
    (CACHE_DIR / f"label_sheet_more_{start}.txt").write_text("\n".join(lines))
    IDS_PATH.write_text(json.dumps(ids, indent=1))
    print(f"{len(picked)} more chunks (L{start:03d} to L{start + len(picked) - 1:03d})")


def record(dose: list[str], units: list[str], add: bool) -> None:
    ids = json.loads(IDS_PATH.read_text())
    labels = json.loads(LABELS_PATH.read_text())
    keep_d = set(labels.get("dose_chunks", [])) if add else set()
    keep_u = set(labels.get("unit_chunks", [])) if add else set()
    labels["dose_chunks"] = sorted(keep_d | {ids[x] for x in dose})
    labels["unit_chunks"] = sorted(keep_u | {ids[x] for x in units})
    labels["labelled_chunks"] = sorted(ids.values())
    LABELS_PATH.write_text(json.dumps(labels, indent=2) + "\n")
    shown = len(ids)
    print(
        f"recorded: {len(labels['dose_chunks'])} dose, {len(labels['unit_chunks'])} "
        f"units-no-dose, {shown - len(labels['dose_chunks']) - len(labels['unit_chunks'])} neither "
        f"(of {shown} shown)"
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("sheet")
    more_parser = sub.add_parser("more")
    more_parser.add_argument("--near", type=int, default=NEAR_MORE)
    more_parser.add_argument("--random", type=int, default=RANDOM_MORE)
    rec = sub.add_parser("record")
    rec.add_argument("--add", action="store_true")
    rec.add_argument("--dose", nargs="*", default=[])
    rec.add_argument("--units", nargs="*", default=[])
    args = parser.parse_args()
    if args.command == "sheet":
        sheet()
    elif args.command == "more":
        more(args.near, args.random)
    else:
        record(args.dose, args.units, args.add)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
