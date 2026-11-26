# STATUS

## Done
- **Paragraph rule B2** (author's choice, 2026-11-22, after rule B failed on two pages): rule B plus (1) a break after the last bullet of a list and (2) a sentence-end break only when the line ended early, meaning the next word would have fitted. Implemented in `spike/paragraphs.py`; the page-by-page helper is `spike/paragraph_walk.py`.
- **Design revised and marked** (2026-11-22, author-approved): tables and figures are placeholders, so placeholder detection replaces the table-garble flag and `see_page` is removed (a chunk with a placeholder and a dose is quoted with both notes); citations read "eBook p. N (PDF M)" with a note on quoted "p. N" print-book references; cleanup strips the watermark and the page footer and joins placeholder lines; paragraph rule B is chosen. Marked "(revised 2026-11-22)" in the design, with a revision note at the top.
- Steps 3 and 4 files committed (`0ea7dbd`). The watermark's email and code appear in no tracked file or commit (checked at run time by `spike/findings.py`).
- **Phase 1, step 3 findings verified** (author's three observations, `spike/findings.py`): 743 pages have table placeholders (872 in all, plus 213 figure placeholders); every page has a watermark (now stripped; the email and code are in no tracked file or history); in-text page references are print-book pages and the gap to the PDF labels is not constant (about 80-97 near print page 300-520, about 150 beyond 1500). Details in `spike_decisions.md` section 3.
- **Phase 1, step 4 prepared:** `spike/paragraphs.py`. Rule A cannot split paragraphs (19 of 20 pages have no blank line). Rule B needs the author's eye check.
- **Phase 1, step 3 (Extraction): done, pass.** 44 sample pages and the whole book: 0 empty, 0 near-empty, 0 failed. Whole book takes 165 s (0.040 s/page). `spike/extraction.py` and `spike/common.py` created. The digit-share rule picks index pages, not tables (open decision for the author). Not committed yet.
- Step 2 committed (`ffc56f7`).
- **Phase 1, step 2 (Page labels): done, pass.** 4,114 pages; anchors match; offset is a single run (PDF page = printed page + 10); the real PDF has `/PageLabels`; an unlabelled PDF returns decimal labels, so "no labels" is detected by the key. `spike/labels.py` created.
- First git commit made (`25676fe`): design, review reports, `.gitignore`, `spike/env_check.py`. `data/`, `.venv/` and the PDF are not tracked.
- Brainstorm, design and review complete. Design `docs/designs/clinic_reference_assistant.md` is **Approved** (2026-11-22). Decisions are in `concepts_brief.md`; review reports are in the project root.
- Design restructured into Phase 1 (the spike, a gate) and Phase 2 (build tasks), after the readiness review.
- **Phase 1, step 1 (Environment): done.** Python 3.13.7 in `.venv/`; pypdf 7.1.1, chromadb 1.5.9, onnxruntime 1.32.0, fastapi, uvicorn, streamlit, httpx, pytest and ruff installed and importing. `.gitignore` and `spike/env_check.py` created. CLAUDE.md and the design now say Python 3.13.

## In progress
- **Phase 2, Task 8 (eval): done and committed.** `app/eval.py` and `tests/test_eval.py` (52 tests); 328 tests pass, `ruff` clean. `python -m app.eval` and `--calibrate` run on the slice index. **Baseline on the 30 questions now in `tests/questions.json` (cutoff 0.5):** top-1 pass 4 of 5 (blind-01 cites PDF 1260, expected 1265-1266); blind 4 of 5; **false answers 6** (unans-05, unans-06, unans-08, fullonly-02, fullonly-05, fullonly-06: all answered from related slice text at distances 0.39 to 0.46); **rule misses 7** (refuse-01, refuse-03, refuse-04, refuse-06, emerg-03, emerg-04, emerg-05); quotes equal to stored chunk 14 of 14; exit code 1 (false answers). Calibration with only 5 answerable questions: largest right-page distance 0.337, smallest unanswerable 0.389; not enough answerable questions to set the cutoff yet.
  - Task 7 is still open: the author's ~20 answerable questions are pending (they change the calibration and the pass rate).
  - Planned next: the policy fix (7 rule misses; author's instruction: lean emergency rules toward over-triggering and check the false-refusal list), then Task 9 (API and UI), then cutoff calibration (Task 11) when the answerable questions are in.

## Next
0. **How to resume:** Task 8 is committed. Next, as the author decided, do the policy fix (7 rule misses, using the author's rows as tests, measure before and after with the eval; lean emergency rules toward over-triggering; keep "symptoms of X" lookups passing). The author's ~20 answerable questions are still pending (Task 7); write them unchanged into `tests/questions.json` when they arrive. Explain each task to the author before starting it.
1. Finish Task 7 (the author's answerable questions).
2. Policy fix, then Tasks 9 to 12 (API and UI, cutoff calibration, full-book run) in the design's order (index, search, policy, ask, question file, eval, API and UI, full-book run).

## Blockers / decisions
- **Phase 1 complete, Gate: pass (author, 2026-11-26).** Evidence and carried-over notes: `docs/designs/spike_decisions.md` section 11. The eval should include page-edge dose questions.
- Chunking is sentence-based with no paragraph rule; the page-edge policy is the "may continue" cue plus a neighbouring-page snippet for flagged dose chunks. Excluded PDF pages: 1-62 and 3674-4114. Slice: PDF 1241-1280, 1801-1840, 2041-2080, 2401-2440, 3646-3673.
- Provisional settings: `cutoff` 0.6 (Task 11 calibrates), `cleanup_version` "1".
- Python 3.13 (3.12 is not installed; the author chose 3.13).
- `httpx2` and `httpcore2` are installed as dependencies of chromadb and related packages.
- Spike scripts live in `spike/` and are exempt from the "test for every new function" rule. `ruff format` at line length 100 reformatted them (formatting only).
- Git: branch `main`, local identity for this repo only. Task 1 is committed (36e5687). Task 2 is committed (d0ebde6). Task 3 is committed (b3f8a8e). Task 4 is committed (1adae10). Task 5 is committed (c31c8b3). Task 6 is committed (b328fc5). Task 7's scaffolding and the first 30 questions are committed (f5c50a7). Task 8 is committed.

## Log
- 2026-11-26: Phase 2 Task 8 done: eval.py, 52 tests; baseline on 30 questions: 6 false answers, 7 rule misses, top-1 4 of 5.
- 2026-11-26: Task 7: blind answer keys filled by the author; full_pages approved; policy fix scheduled after Task 8.
- 2026-11-26: Task 7: 30 of the author's question rows written to tests/questions.json; 7 of 11 refusal and emergency rows are misclassified by the current rules.
- 2026-11-26: Phase 2 Task 7 (assistant part): template, off-book questions and the question-writing guide with the 16 page-edge dose pages created; waiting for the author's questions.
- 2026-11-26: Phase 2 Task 6 done: ask.py, 36 tests; dose pattern extended to units/kg and similar; real slice answers checked.
- 2026-11-26: Phase 2 Task 5 done: policy.py, 73 tests; borderline verdicts set; doc name and cutoff aligned with the design; slice index rebuilt.
- 2026-11-26: Phase 2 Task 4 done: search.py, 19 tests; sample queries on the slice index return the expected pages.
- 2026-11-26: Phase 2 Task 3 done: index.py, 46 tests; slice indexed (977 chunks, 17 s).
- 2026-11-26: Phase 2 Task 2 done: extract.py, 70 unit tests and 5 real-PDF tests; output identical to the spike's cleanup on all pages.
- 2026-11-26: Phase 2 Task 1 done: config, tests, requirements, pyproject, README, .env.example, CLAUDE.md edits.
- 2026-11-26: Phase 1 complete. Author set Gate: pass.
- 2026-11-26: Phase 1 step 10 approved and committed (78a3bca); step 11 audit done, evidence table written; awaiting the gate decision.
- 2026-11-26: Phase 1 step 9 committed (3ba312f); step 10 proposed: excluded ranges 1-62 and 3678-4114 (17,645 chunks, 1 over the token limit) and a 5-range, 188-page slice.
- 2026-11-26: Phase 1 step 9 measured: 17,448 chunks, 7 ms per chunk, whole index about 5 min, Chroma about 124 MB.
- 2026-11-26: Phase 1 step 8 done: placeholder pass, dose pass (0/36 missed, 5/33 flagged), page-edge fail (18.3%) with the author's policy option 2; design updated.
- 2026-11-25: Step 8 placeholder check passes (872 tables, 213 figures; 3 captions lose the closing bracket at a page end). Dose labelling sheet ready.
- 2026-11-25: Phase 1 step 7 measured: cosine set at creation (default l2), upsert overwrites, max batch 5,461, fake embedder accepted; a near-miss query is as close as a true match.
- 2026-11-25: Phase 1 step 6 measured: model downloaded (79.3 MB, 3.2 s); 433 of 18,240 chunks over 256 tokens, all but 12 on the back-of-book index, none on body pages.
- 2026-11-25: Phase 1 step 5 measured (cleanup.py): 809 line-end hyphens, 782 kept; NFC proposed; 44% of placeholders sit mid-sentence. Author approved both rules; committed.
- 2026-11-25: Eye check stopped after 12 counted pages (B3 8.3%); author chose the sentence-chunking fallback; ran the micro-unit extraction check.
- 2026-11-22: Brainstormed the concept, wrote `concepts_brief.md`, settled all 11 decisions, created STATUS.md, applied CLAUDE.md edits.
- 2026-11-22: Drafted and saved the design; ran the review (stages 5 to 9); applied the Stage 5 decisions and restructured the plan into Phase 1 and Phase 2.
- 2026-11-22: Applied the author's decisions: design revised and marked, spike files for steps 3 and 4 committed (`0ea7dbd`), paragraph views regenerated with placeholder joining.
- 2026-11-22: Verified the author's three findings; stripped the watermark; prepared step 4 (rule A cannot split paragraphs; rule B awaits the author's check).
- 2026-11-22: Phase 1 step 3 (extraction) passed: whole book extracts with no empty pages; digit-share rule finds index pages, not tables.
- 2026-11-22: git init and first commit; checked `httpx2`; Phase 1 step 2 (page labels) passed and recorded in `spike_decisions.md`.
- 2026-11-22: Marked the design Approved. Phase 1 step 1: `python3.12` missing, chose 3.13, venv and libraries installed and import OK; CLAUDE.md and design updated to 3.13; `spike_decisions.md` created with section 1.
