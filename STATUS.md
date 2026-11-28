# Status

## Done
- **Brainstorm, design, review:** `concepts_brief.md`, `docs/designs/clinic_reference_assistant.md` (Approved 2026-11-22, updated since), review reports in the project root.
- **Phase 1, the spike:** steps 1-11 measured; **Gate: pass (author, 2026-11-26)**. Evidence: `docs/designs/spike_decisions.md`.
- **Phase 2, Tasks 1-12 committed:** config (36e5687), extract (d0ebde6), index (b3f8a8e), search (1adae10), policy (c31c8b3), ask (b328fc5), eval and question files (f5c50a7, d713980, c6c7690), API and UI (ccdda50), tuning and the full book (2f62140), local re-ranker (8e65f37), OpenRouter model selector (25cceb3, 036fa95).
- **After the build:** the staged model comparison, a code review and its fixes (f43ecfc), the README and final results (13abe3e, dda44ff), timing and the log summary.
- **Results (re-ranker is the default):** top-1 16 of 25 (64%) on the slice and 20 of 31 (65%) on the full book; 0 false answers; 0 rule misses; every quote equals the stored chunk; blind 4 of 5. The 70% top-1 target is **not met; the author accepted that** (recorded in the design Goals).
- **Tests:** 617 pass (5 `realpdf` tests are opt-in); lint clean.

## In progress
- Nothing. The working tree is clean after the last commit.

## Next
0. **How to resume (retrieval plan, see README "Next step"):** the ceiling is retrieval: hit@5 is 88% slice and 81% full, the right chunk is in the top 10 for 25/25 and 29/31. Order: (1) 20 more author questions, (2) pool of 10 for the re-ranker and the model selector (needs the author's approval to change the "top 5 only" rule), (3) better local embedder, (4) hybrid keyword search, (5) query rewriting or HyDE with a frontier model (question only), (6) overlapping chunks. Adoption rule: 0 false answers, top-1 not worse on either scope, a gain of several questions. Nothing started.
1. Earlier state: everything is built, measured, documented and committed. Optional ideas, none started: (a) 20 more author-written questions, mostly unanswerable and near-miss, to firm up the 1.75 cutoff (it rests on 14 and 8 unanswerable questions); (b) overlapping chunks for the "key fact in a neighbouring chunk" failures (needs a re-index and the eval adoption rule); (c) the splitter-after-numbers and `page_label` items, skipped (see the log); (d) dashboards, alerts and log rotation, not built.
2. To run the app: README Setup; `uvicorn app.main:app --host 127.0.0.1 --port 8001`, then `streamlit run ui/streamlit_app.py`. Default is fully local; `CLINIC_SELECTOR=llm` sends text to OpenRouter.

## Blockers / decisions
- No blockers.
- Settings: distance cutoff 0.38 (fallback gate), re-ranker score cutoff 1.75 (default gate), top-k 5, `cleanup_version` "1", model selector off by default (`anthropic/claude-haiku-5.5`, `CLINIC_TOOL_CHOICE=auto` for Sonnet).
- Chunking is sentence-based, no paragraph rule, page-bounded; page-edge policy is the "may continue" cue plus a neighbouring-page snippet for flagged dose chunks. Excluded PDF pages 1-62 and 3674-4114. Slice: PDF 1241-1280, 1801-1840, 2041-2080, 2401-2440, 3646-3673 (188 pages).
- Known over-trigger kept on purpose (author: lean emergency rules toward over-triggering): "How is a patient having chest pain evaluated?" gets the emergency reply.
- Not verified: OpenRouter's and Anthropic's data-retention policies; the re-ranker model's licence (believed Apache-2.0).
- Port 8000 is used by another project on this machine, so the API uses 8001. Python 3.13 (3.12 not installed).
- Spike scripts in `spike/` are exempt from the "test for every new function" rule.
- Git: branch `main`, local identity for this repo only. `.env`, `data/` and the PDF are not tracked.

## Log
- 2026-11-27: README gained a "Limitations and what did not work" section and a "Next step: fix the retrieval misses" plan; STATUS.md Next updated.
- 2026-11-27: STATUS.md and CLAUDE.md refreshed; timing and the log summary committed.
- 2026-11-26: Timing and log summary: `total_ms/search_ms/rerank_ms/select_ms` in the trace, log line and Why panel; `app/logs.py` (`python -m app.logs`); 617 tests. Local full-book eval: total median 58 ms, p95 69 ms; search 39 ms; re-rank 20 ms.
- 2026-11-26: Splitter and `page_label` review items measured and skipped by the author (digit guard blocks about 1,900 of 88,000 cuts; fix would only remove 3 oversize chunks; `page_label` is 13 s of 4m44s). Reopen only with a rebuild, `cleanup_version` 2 and the eval adoption rule.
- 2026-11-26: Review fixes (f43ecfc): wider emergency rules, patient-details screen for the selector, safe re-ranker load, log lock, tolerant tool-call reply, UI `.env` address, stale docs; 587 tests.
- 2026-11-26: 70% top-1 shortfall accepted by the author; design and README refreshed with final results (13abe3e, dda44ff).
- 2026-11-26: Staged model comparison complete (036fa95): Haiku 19/25 slice and 20/31 full, Sonnet 20/25 and 21/31, re-ranker 16/25 and 20/31, 0 false answers everywhere; adoption rule not met, so the re-ranker stays the default and the selector is opt-in.
- 2026-11-26: Task 12 (25cceb3): OpenRouter model selector (`app/select.py`), `.env` loading, `--compare`. A test once read the real `.env` and made one real run (about 85k tokens); fixed so tests never read `.env`.
- 2026-11-26: Milestone 2 designed (model decides alone, falls back to the re-ranker answer on failure, haiku default, re-ranker order), then revised for OpenRouter (httpx, no vendor SDK).
- 2026-11-26: Task 11 (8e65f37): local cross-encoder re-ranker, score gate 1.75; top-1 64% slice, 65% full; 0 false answers.
- 2026-11-26: Task 10 done: 20 answerable questions added; cutoff set to 0.38 (0 false answers on both scopes); top-1 48% slice, 52% full (threshold 70% not met); hit@5 88% and 81%. Milestone 1 measured.
- 2026-11-26: Blind questions set valid for both scopes; fullonly-03 and fullonly-06 recorded as near-miss failures; blind-01 is a retrieval miss (not in top 5).
- 2026-11-26: Task 10 started: default port changed to 8001; full-book index built (17,635 chunks, 4m44s); full-book eval baseline recorded (7 of 8 unanswerable answered at cutoff 0.5).
- 2026-11-26: Phase 2 Task 9 done: API and UI, 50 tests; all six response types checked on the real slice index. Port 8000 is used by another project on this machine.
- 2026-11-26: Policy fix: rule misses 7 to 0 on the author's rows; 0 of 506 reference questions flagged before and after.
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
