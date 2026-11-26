"""Phase 1, step 4: walk through the paragraph eye check one page at a time (rule B3).

Throwaway helper. Run from the repository root:
    .venv/bin/python spike/paragraph_walk.py show 2415
    .venv/bin/python spike/paragraph_walk.py record 2415 --no A3 A7 --yes B1 --p-yes P1 P2
    .venv/bin/python spike/paragraph_walk.py skip 4058 --reason "..."

"show" lists spots on one page. Spots A are places where rule B3 breaks. Spots B are
places where a sentence ends and a capital follows but B3 did not break. Spots P are the
two sides of a table or figure placeholder line. For each, the author says whether a new
paragraph really starts after the bar.
"record" takes the spots where the answer was surprising: --no for A spots where NO new
paragraph starts (wrong splits), --yes for B spots where one DOES start (missed breaks).
It stores the true breaks, so any rule can be re-scored later. P spots are stored
separately and are not counted. A heading stays with the paragraph that follows it, and
a bullet list counts as one block with its introducing sentence (author's decisions).
"""

import argparse
import json
import re

from common import (
    LABELS_PATH,
    RUNS_OF_BLANKS,
    join_placeholders,
    load_pages,
    strip_watermark,
)
from paragraphs import breaks_rule_b3, strip_footer, suppressed_sentence_ends

WORDS_SHOWN = 7
PLACEHOLDER_LINE = re.compile(r"^\[(?:Table|Fig\.) \d+-\d+\.")
SHAPED_B3 = {
    768,
    965,
    2068,
}  # pages whose mistakes shaped B3, so they are partly in-sample


def key(line: str) -> str:
    """Last 28 non-space characters of a line: how a break is stored."""
    return re.sub(r"\s+", "", line)[-28:]


def page_lines(index: int) -> tuple[dict, list[str]]:
    """The page's own lines: watermark and footer removed, placeholders on one line,
    no hyphen join."""
    page = {p["index"]: p for p in load_pages()}[index]
    text = RUNS_OF_BLANKS.sub(" ", join_placeholders(strip_watermark(page["text"])))
    lines = strip_footer(text.split("\n"), page["label"])
    return page, [line for line in lines if line.strip()]


def words(text: str, first: bool) -> str:
    chosen = text.split()[:WORDS_SHOWN] if first else text.split()[-WORDS_SHOWN:]
    return " ".join(chosen)


def spots(lines: list[str]) -> tuple[list[int], list[int], list[int]]:
    breaks = breaks_rule_b3(lines)
    a = sorted(i for i in breaks if i < len(lines) - 1)
    b = suppressed_sentence_ends(lines, breaks)
    p: list[int] = []
    for i, line in enumerate(lines):
        if PLACEHOLDER_LINE.match(line.strip()):
            p += [j for j in (i - 1, i) if 0 <= j < len(lines) - 1]
    return a, b, p


def show(index: int) -> None:
    page, lines = page_lines(index)
    a, b, p = spots(lines)
    print(
        f"Find the page with {page['label']} printed at the bottom (file position {index + 1})."
    )
    print(f"Rule B3 cuts it into {len(breaks_rule_b3(lines))} paragraphs.\n")
    groups = (
        ("A", a, "the program puts a break here"),
        ("B", b, "a sentence ends here but the program did NOT break"),
        ("P", p, "around a table or figure placeholder (not counted)"),
    )
    for tag, found, meaning in groups:
        print(f"SPOTS {tag}: {meaning}. Does a new paragraph start after the bar?\n")
        for n, i in enumerate(found, start=1):
            print(
                f"{tag}{n}. ...{words(lines[i], False)}  |  {words(lines[i + 1], True)}..."
            )
        if not found:
            print("(none)")
        print()


def b3_counts(entry: dict) -> tuple[int, int]:
    """(wrong, paragraphs) for rule B3 on one stored page, against its true breaks."""
    _, lines = page_lines(entry["index"])
    got = {key(lines[k]) for k in breaks_rule_b3(lines) if k < len(lines) - 1}
    truth = set(entry["truth_breaks"])
    return len(got ^ truth), len(truth) + 1


def tally(labels: dict) -> str:
    counted = [
        c
        for c in labels["paragraph_checks"]
        if "truth_breaks" in c and "rule_b2_fitted" not in c and "skipped" not in c
    ]
    out = []
    for name, group in (
        ("all counted pages", counted),
        (
            "excluding pages that shaped B3",
            [c for c in counted if c["index"] not in SHAPED_B3],
        ),
    ):
        scores = [b3_counts(c) for c in group]
        wrong, total = sum(s[0] for s in scores), sum(s[1] for s in scores)
        share = f"{wrong / total:.1%}" if total else "n/a"
        out.append(
            f"rule B3, {name}: {len(group)} pages, {total} paragraphs, {wrong} wrong ({share}; limit 10%)"
        )
    return "\n".join(out)


def record(
    index: int, no: list[str], yes: list[str], p_yes: list[str], note: str
) -> None:
    _, lines = page_lines(index)
    a, b, p = spots(lines)
    wrong_a = {a[int(s[1:]) - 1] for s in no}
    right_b = {b[int(s[1:]) - 1] for s in yes}
    truth = {key(lines[i]) for i in (set(a) - wrong_a) | right_b}
    labels = json.loads(LABELS_PATH.read_text())
    checks = labels.get("paragraph_checks", [])
    entry = next((c for c in checks if c["index"] == index), None)
    if entry is None:
        entry = {"index": index}
        checks.append(entry)
    entry["rule_b3"] = {
        "paragraphs": len(breaks_rule_b3(lines)),
        "wrong_splits": len(wrong_a),
        "wrong_merges": len(right_b),
    }
    entry["truth_breaks"] = sorted(truth)
    entry["placeholder_breaks"] = sorted(key(lines[p[int(s[1:]) - 1]]) for s in p_yes)
    if note:
        entry["note_b3"] = note
    labels["paragraph_checks"] = sorted(checks, key=lambda c: c["index"])
    LABELS_PATH.write_text(json.dumps(labels, indent=2) + "\n")
    print(f"recorded index {index}: {entry['rule_b3']}")
    print(tally(labels))


def skip(index: int, reason: str) -> None:
    labels = json.loads(LABELS_PATH.read_text())
    checks = labels.get("paragraph_checks", [])
    entry = next((c for c in checks if c["index"] == index), None)
    if entry is None:
        entry = {"index": index}
        checks.append(entry)
    entry["skipped"] = reason
    labels["paragraph_checks"] = sorted(checks, key=lambda c: c["index"])
    LABELS_PATH.write_text(json.dumps(labels, indent=2) + "\n")
    print(f"skipped index {index}: {reason}")
    print(tally(labels))


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("show").add_argument("index", type=int)
    skip_parser = sub.add_parser("skip")
    skip_parser.add_argument("index", type=int)
    skip_parser.add_argument("--reason", required=True)
    record_parser = sub.add_parser("record")
    record_parser.add_argument("index", type=int)
    record_parser.add_argument(
        "--no", nargs="*", default=[], help="A spots with no new paragraph"
    )
    record_parser.add_argument(
        "--yes", nargs="*", default=[], help="B spots with a new paragraph"
    )
    record_parser.add_argument(
        "--p-yes", nargs="*", default=[], help="P spots with a new paragraph"
    )
    record_parser.add_argument("--note", default="")
    args = parser.parse_args()
    if args.command == "show":
        show(args.index)
    elif args.command == "skip":
        skip(args.index, args.reason)
    else:
        record(args.index, args.no, args.yes, args.p_yes, args.note)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
