"""Phase 1, step 8: a labelling sheet for the page-edge check.

Throwaway helper. Run from the repository root:
    .venv/bin/python spike/edge_sheet.py sheet
    .venv/bin/python spike/edge_sheet.py record --cut E001 E005 --dose-cut E005

"sheet" writes data/cache/spike/edge_sheet.txt (git-ignored): 40 page breaks picked at random
from the dose-containing chunks that are first or last on their page (picked without any
cut or continues rule). Each item shows the end of the page before the break and the start
of the page after it; a marker says which side holds the dose chunk. The author marks an
item "cut" when the sentence or list continues across the break, and "dose-cut" when what
continues is the dose or a list of doses. "record" stores chunk ids only, no book text, under
edge_items in data/spike_labels.json, together with the draft rule's flag for each item.
"""

import argparse
import collections
import json
import random

from chunker import chunk_page  # noqa: F401  (all_chunks uses it)
from common import CACHE_DIR, LABELS_PATH
from detectors import DOSE
from label_sheet import all_chunks

ITEMS = 40
SEED = 11
SHOWN = 220
SHEET_PATH = CACHE_DIR / "edge_sheet.txt"
IDS_PATH = CACHE_DIR / "edge_sheet_ids.json"


def draft_flag(key: str, side: str, text: str) -> bool:
    """The design's draft rule: first chunk starts in lowercase, last chunk has no . ? !"""
    return text[:1].islower() if side == "first" else text.rstrip()[-1:] not in ".?!"


def candidates(chunks: dict[str, dict]) -> list[dict]:
    by: dict[int, list[str]] = collections.defaultdict(list)
    for key, c in chunks.items():
        by[c["page"]].append(key)
    found = []
    for page, keys in by.items():
        first, last = keys[0], keys[-1]
        if DOSE.search(chunks[first]["text"]) and by.get(page - 1):
            found.append(
                {
                    "dose": first,
                    "side": "first",
                    "before": by[page - 1][-1],
                    "after": first,
                }
            )
        if DOSE.search(chunks[last]["text"]) and by.get(page + 1):
            found.append(
                {"dose": last, "side": "last", "before": last, "after": by[page + 1][0]}
            )
    return found


def sheet() -> None:
    chunks = all_chunks()
    pool = candidates(chunks)
    picked = random.Random(SEED).sample(pool, ITEMS)
    ids, lines = (
        {},
        [
            "For each break: cut = the sentence or list continues across the break;",
            "dose-cut = what continues is the dose, or a list of doses. [DOSE] marks the chunk with a dose.",
            "Answer like: cut E001 E005; dose-cut E005",
            "",
        ],
    )
    for n, item in enumerate(picked, start=1):
        eid = f"E{n:03d}"
        ids[eid] = {
            **item,
            "flag": draft_flag(
                item["dose"], item["side"], chunks[item["dose"]]["text"]
            ),
        }
        before, after = chunks[item["before"]], chunks[item["after"]]
        mark_b = " [DOSE]" if item["dose"] == item["before"] else ""
        mark_a = " [DOSE]" if item["dose"] == item["after"] else ""
        lines += [
            f"{eid}",
            f"  end of printed p.{before['label']}{mark_b}: ...{before['text'][-SHOWN:]}",
            f"  start of printed p.{after['label']}{mark_a}: {after['text'][:SHOWN]}...",
            "",
        ]
    SHEET_PATH.write_text("\n".join(lines))
    IDS_PATH.write_text(json.dumps(ids, indent=1))
    print(f"{len(picked)} breaks written to {SHEET_PATH} (pool of {len(pool)})")


def record(cut: list[str], dose_cut: list[str]) -> None:
    ids = json.loads(IDS_PATH.read_text())
    labels = json.loads(LABELS_PATH.read_text())
    labels["edge_items"] = [
        {
            "id": eid,
            "dose_chunk": v["dose"],
            "side": v["side"],
            "flag": v["flag"],
            "cut": eid in cut,
            "dose_cut": eid in dose_cut,
        }
        for eid, v in ids.items()
    ]
    LABELS_PATH.write_text(json.dumps(labels, indent=2) + "\n")
    items = labels["edge_items"]
    print(f"recorded {len(items)} items: {len(cut)} cut, {len(dose_cut)} dose-cut")


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("sheet")
    rec = sub.add_parser("record")
    rec.add_argument("--cut", nargs="*", default=[])
    rec.add_argument("--dose-cut", nargs="*", default=[])
    args = parser.parse_args()
    if args.command == "sheet":
        sheet()
    else:
        record(args.cut, args.dose_cut)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
