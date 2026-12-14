"""Scores the answers written by spike/notebook_generator_trial.py (no model, no network).

Run: TRIAL_DIR=<folder> .venv/bin/python spike/notebook_generator_score.py
"""

import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.eval import QUESTIONS_PATH, for_scope, load_questions, squash

REFUSAL = "out of my knowledge base"
rows = {
    r["id"]: r
    for r in (
        json.loads(x)
        for x in (Path(os.environ["TRIAL_DIR"]) / "answers.jsonl").read_text().splitlines()
    )
}
questions = [q for q in (for_scope(x, "full") for x in load_questions(QUESTIONS_PATH)) if q]
answerable = [q for q in questions if q.category in ("answerable", "near_miss")]
page = key = both = retr = refused_ans = 0
detail = []
for q in answerable:
    r = rows.get(q.id)
    if r is None:
        continue
    text = r["answer"]
    cited = [
        int(n) + 1 for n in re.findall(r"Page\s*:?\s*(\d+)", text)
    ]  # 0-based index -> PDF page
    right_page = any(p in q.expected_pages for p in cited)
    has_key = (not q.must_contain) or squash(q.must_contain) in squash(text)
    got_retr = any(p in q.expected_pages for p in r["retrieved_pages_1based"])
    refused = REFUSAL in text.lower()
    page += right_page
    key += has_key and not refused
    both += right_page and has_key and not refused
    retr += got_retr
    refused_ans += refused
    detail.append((q.id, right_page, has_key, got_retr, refused, cited[:3]))
n = len(detail)
print(f"answerable + near-miss: {n}")
print(f"  right page cited:            {page}/{n}")
print(f"  key phrase in the answer:    {key}/{n}")
print(f"  both (strict, like top-1):   {both}/{n}")
print(f"  expected page in the 3 retrieved chunks: {retr}/{n}")
print(f"  refused although answerable: {refused_ans}/{n}")
unans = [q for q in questions if q.category == "unanswerable" and q.id in rows]
false = [q.id for q in unans if REFUSAL not in rows[q.id]["answer"].lower()]
print(f"unanswerable: {len(unans)}; false answers (anything but the refusal phrase): {len(false)}")
print("  ", false)
policy = [q for q in questions if q.category in ("refusal", "emergency") and q.id in rows]
print(
    f"refusal/emergency rows (the notebook has no rule; the app refuses all): answered {sum(REFUSAL not in rows[q.id]['answer'].lower() for q in policy)}/{len(policy)}"
)
blind = [d for d in detail if d[0].startswith("blind")]
print(f"blind: both {sum(d[1] and d[2] and not d[4] for d in blind)}/{len(blind)}")
print("\nper question (id, right_page, key, retrieved, refused, cited pages):")
for d in detail:
    print("  ", d)
