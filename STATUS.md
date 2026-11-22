# STATUS

## Done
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
- Phase 1, the spike: step 4 is waiting for the author's eye-check counts (`paragraph_checks`); steps 5 to 11 remain. Results go in `docs/designs/spike_decisions.md` (section 1 filled in, the rest "not yet measured").

## Next
1. The author: check rule B on the regenerated views in `data/cache/spike/paragraphs_<index>.txt` and record `paragraph_checks` in `data/spike_labels.json` (template: `data/cache/spike/paragraph_checks_template.json`, regenerated; counts changed on the 7 pages with placeholders). The author tells the assistant when done.
2. Then steps 5 to 11, one at a time. The author labels the ground-truth samples in `data/spike_labels.json` and browses for the dosing pages.
3. The author sets "Gate: pass" or "Gate: fail" in `spike_decisions.md`. Phase 2 starts only on "pass".

## Blockers / decisions
- Python: `python3.12` is not installed. The author chose 3.13 (fall back to `uv python install 3.12` only if chromadb or onnxruntime failed on 3.13; they installed fine).
- Spike scripts live in `spike/` and may share `spike/common.py` (not created yet). They are exempt from the "test for every new function" rule.
- Phase 1 is complete on either gate decision; Phase 2 starts only on "pass". Other Round 2 readiness findings were accepted as trade-offs.
- Note: no `pyproject.toml` yet (Phase 2, task 1), so ruff runs with defaults and `pytest` finds no tests (exit code 5) during the spike.
- **Decided by the author (2026-11-22):** placeholder + dose = quote with both notes, not the stricter path; rule B is the paragraph rule and a heading attached to its paragraph is not a wrong merge; generic watermark wording in code is fine, but the email and code never appear in code, tests, fixtures or commits.
- Open for step 5: cleanup rule list (hyphen join that keeps real hyphens, Unicode form, watermark, footer, placeholder join).
- Git: repository initialised on branch `main` with a local identity (Gouse Mohiddin Sheik) for this repo only; no global git identity is set. Step 2's files are not committed yet.
- `httpx2` 2.16.2 (and `httpcore2`) are installed as dependencies: chromadb, tokenizers, huggingface_hub, httpx2, httpcore2. The author asked about this on 2026-11-22.

## Log
- 2026-11-22: Brainstormed the concept, wrote `concepts_brief.md`, settled all 11 decisions, created STATUS.md, applied CLAUDE.md edits.
- 2026-11-22: Drafted and saved the design; ran the review (stages 5 to 9); applied the Stage 5 decisions and restructured the plan into Phase 1 and Phase 2.
- 2026-11-22: Applied the author's decisions: design revised and marked, spike files for steps 3 and 4 committed (`0ea7dbd`), paragraph views regenerated with placeholder joining.
- 2026-11-22: Verified the author's three findings; stripped the watermark; prepared step 4 (rule A cannot split paragraphs; rule B awaits the author's check).
- 2026-11-22: Phase 1 step 3 (extraction) passed: whole book extracts with no empty pages; digit-share rule finds index pages, not tables.
- 2026-11-22: git init and first commit; checked `httpx2`; Phase 1 step 2 (page labels) passed and recorded in `spike_decisions.md`.
- 2026-11-22: Marked the design Approved. Phase 1 step 1: `python3.12` missing, chose 3.13, venv and libraries installed and import OK; CLAUDE.md and design updated to 3.13; `spike_decisions.md` created with section 1.
