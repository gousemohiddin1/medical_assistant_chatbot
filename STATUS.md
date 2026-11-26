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
- **Phase 1, step 4 closed by the author (2026-11-25): the eye check stopped; fallback chosen = sentence-based chunking, no paragraph rule.** B3 scored 9 wrong of 108 (8.3%) on 12 pages, under the 10% limit, but the author judged the errors structural (a label such as "Pregnant women:" is followed by text that continues its paragraph). Pages 1250 and 2226 were not checked. Details in `spike_decisions.md` section 4. The author approved sentence-based chunking (2026-11-25) and the design is updated.
  - Findings for step 5 are listed in `spike_decisions.md` section 4: placeholders can sit mid-sentence (lift out, rejoin) or between paragraphs; link text can extract as an empty line; the hyphen join deletes real hyphens.
  - Micro-unit check (`spike/units_check.py`): the book writes micro as U+03BC (Greek mu), 652 times, and pypdf puts it on its own line ("30 |μ|g/day"). It is never the U+00B5 micro sign, and "mcg" appears 0 times. All 652 μ sit on a line of their own between the number and the unit letters (638 of them followed by a unit letter on the next line), so the dose pattern and cleanup must handle "30 \nμ\ng/day" as "30 μg/day".
- Phase 1, the spike: steps 5 to 11 remain after this.

## Next
1. Phase 1 step 8 in progress: placeholder check done (pass, `spike/detectors.py`); dose check done (pass: 0 of 36 missed, 5 of 33 flagged); page-edge check FAILED the 2% limit (18.3% of dose chunks cut at an edge, 5.0% dose-cut); the author chose policy option 2 (cue plus a neighbouring-page snippet for flagged dose chunks); design updated. Step 8 committed. Step 9 measured and committed (`spike_decisions.md` section 9): 17,448 chunks, about 5 min to index, about 124 MB. Step 10 approved by the author (2026-11-26) and committed: excluded PDF pages 1-62 and 3674-4114 (17,636 chunks); slice = 5 ranges, 188 pages (PDF 1241-1280, 1801-1840, 2041-2080, 2401-2440, 3646-3673). **Phase 1 complete: Gate: pass (author, 2026-11-26).** Phase 2 starts at task 1 (`app/config.py`); the author asked for an explanation of each task before it starts. Carry into Phase 2: the eval should include page-edge dose questions; the proposed CLAUDE.md rule about printed page numbers is still unapproved.  Step 7 passed 2026-11-25.
2. Then steps 5 to 11, one at a time.
3. The author sets "Gate: pass" or "Gate: fail" in `spike_decisions.md`. Phase 2 starts only on "pass".

## Blockers / decisions
- Python: `python3.12` is not installed. The author chose 3.13 (fall back to `uv python install 3.12` only if chromadb or onnxruntime failed on 3.13; they installed fine).
- Spike scripts live in `spike/` and may share `spike/common.py` (not created yet). They are exempt from the "test for every new function" rule.
- Phase 1 is complete on either gate decision; Phase 2 starts only on "pass". Other Round 2 readiness findings were accepted as trade-offs.
- Note: no `pyproject.toml` yet (Phase 2, task 1), so ruff runs with defaults and `pytest` finds no tests (exit code 5) during the spike.
- **Decided by the author (2026-11-22):** placeholder + dose = quote with both notes, not the stricter path; rule B is the paragraph rule and a heading attached to its paragraph is not a wrong merge; generic watermark wording in code is fine, but the email and code never appear in code, tests, fixtures or commits.
- **Design question for later (not for the eye check):** should the back-of-book subject index and the drug-name list (e.g. printed pages 3673 and 3859 and the pages near them) be indexed at all? They hold names and page numbers but no answers, and they match many queries. A reviewer suggested excluding or down-weighting them.
- Open for step 5: cleanup rule list (hyphen join that keeps real hyphens, Unicode form, watermark, footer, placeholder join).
- Git: repository initialised on branch `main` with a local identity (Gouse Mohiddin Sheik) for this repo only; no global git identity is set. Step 2's files are not committed yet.
- `httpx2` 2.16.2 (and `httpcore2`) are installed as dependencies: chromadb, tokenizers, huggingface_hub, httpx2, httpcore2. The author asked about this on 2026-11-22.

## Log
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
