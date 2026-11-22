# STATUS

## Done
- **Phase 1, step 2 (Page labels): done, pass.** 4,114 pages; anchors match; offset is a single run (PDF page = printed page + 10); the real PDF has `/PageLabels`; an unlabelled PDF returns decimal labels, so "no labels" is detected by the key. `spike/labels.py` created.
- First git commit made (`25676fe`): design, review reports, `.gitignore`, `spike/env_check.py`. `data/`, `.venv/` and the PDF are not tracked.
- Brainstorm, design and review complete. Design `docs/designs/clinic_reference_assistant.md` is **Approved** (2026-11-22). Decisions are in `concepts_brief.md`; review reports are in the project root.
- Design restructured into Phase 1 (the spike, a gate) and Phase 2 (build tasks), after the readiness review.
- **Phase 1, step 1 (Environment): done.** Python 3.13.7 in `.venv/`; pypdf 7.1.1, chromadb 1.5.9, onnxruntime 1.32.0, fastapi, uvicorn, streamlit, httpx, pytest and ruff installed and importing. `.gitignore` and `spike/env_check.py` created. CLAUDE.md and the design now say Python 3.13.

## In progress
- Phase 1, the spike: steps 3 to 11 remain. Results go in `docs/designs/spike_decisions.md` (section 1 filled in, the rest "not yet measured").

## Next
1. Phase 1, step 3: extraction on the sample pages (default pypdf mode), empty pages, seconds per page, text dumps for inspection.
2. Steps 4 to 11 in order, one at a time. The author labels the ground-truth samples in `data/spike_labels.json` and browses for the dosing pages.
3. The author sets "Gate: pass" or "Gate: fail" in `spike_decisions.md`. Phase 2 starts only on "pass".

## Blockers / decisions
- Python: `python3.12` is not installed. The author chose 3.13 (fall back to `uv python install 3.12` only if chromadb or onnxruntime failed on 3.13; they installed fine).
- Spike scripts live in `spike/` and may share `spike/common.py` (not created yet). They are exempt from the "test for every new function" rule.
- Phase 1 is complete on either gate decision; Phase 2 starts only on "pass". Other Round 2 readiness findings were accepted as trade-offs.
- Note: no `pyproject.toml` yet (Phase 2, task 1), so ruff runs with defaults and `pytest` finds no tests (exit code 5) during the spike.
- Git: repository initialised on branch `main` with a local identity (Gouse Mohiddin Sheik) for this repo only; no global git identity is set. Step 2's files are not committed yet.
- `httpx2` 2.16.2 (and `httpcore2`) are installed as dependencies: chromadb, tokenizers, huggingface_hub, httpx2, httpcore2. The author asked about this on 2026-11-22.

## Log
- 2026-11-22: Brainstormed the concept, wrote `concepts_brief.md`, settled all 11 decisions, created STATUS.md, applied CLAUDE.md edits.
- 2026-11-22: Drafted and saved the design; ran the review (stages 5 to 9); applied the Stage 5 decisions and restructured the plan into Phase 1 and Phase 2.
- 2026-11-22: git init and first commit; checked `httpx2`; Phase 1 step 2 (page labels) passed and recorded in `spike_decisions.md`.
- 2026-11-22: Marked the design Approved. Phase 1 step 1: `python3.12` missing, chose 3.13, venv and libraries installed and import OK; CLAUDE.md and design updated to 3.13; `spike_decisions.md` created with section 1.
