# Stage 8: Intermediate Zoom Out Review

* **Target:** `docs/designs/clinic_reference_assistant.md` (full file, 609 lines)
* **Date:** 2026-11-22
* **Reviewer:** `egm-zoom-out`, run in a fresh context. It was given the design, the zoom-out standard and the Stage 5 report (`zoom_out_report.md`), and asked whether the earlier findings were addressed and whether new additions made the design larger than it needs to be. It read no other project file, so it did not see the reasons behind the author's decisions.
* **Result:** no Blockers. The reviewer's verdict is "passes with Major findings": 6 Major and 4 Nit. The context check passed and there is no source code to reuse.

## How the Stage 5 findings stand

| Stage 5 finding | Status per the reviewer |
| --- | --- |
| 1. Embedder limit and chunk size | Addressed: the spike is a gate and the chunk rules are provisional. |
| 2. Page-break cuts | Addressed with continuation cues. See N3 for the added complexity. |
| 3. Table and dose | Addressed with `see_page`. See N3. |
| 4. Cutoff as the only gate | Deferred to Future Improvements, which the reviewer finds acceptable. |
| 5. Rule misses | Partly addressed: the limit is admitted and false-refusal and false-emergency counts are in the eval. |
| 6. Pass criteria | Addressed: top-1 threshold, one denominator, blind questions. |
| 7. Index rebuild | Addressed with the settings hash. See N1. |
| 8. Weeds in the detailed plan | Mostly addressed. Some detail came back (R1). |
| 9. Milestone 2 detail | Mostly addressed. Still scattered (R2). |
| 10. Logging weight | Not addressed (R3). |
| 11. Raw text in three places | Addressed: the cache is the single source. |
| 12. Standalone document | Mostly addressed (N4). |

## Findings

### Reintroduced or still open

**R1. Implementation detail is back in the plan (Major).**
* **Scope:** lines 193-207 and 411-447.
* **Issue:** The document specifies the table-flag thresholds, an abbreviation list, the dose-pattern unit list, every UI message in full, UI timeouts and the exact phrases for each rule (e1, e2, r1 to r3).
* **Why it matters:** The spike will change all of these, and the document calls them placeholders. Writing them here makes the design look more settled than it is, and the document goes stale quickly.
* **Suggested change:** Keep the settings table but only name the settings. Move numbers, message wording and pattern phrases to `config.py` and `policy.py` when they are built. Keep the rule names, reason codes and the legitimate-lookup list.

**R2. Milestone 2 is still spread across the document and shapes Milestone 1 (Major).**
* **Scope:** Goals (line 30), Decisions (130), the response shape (136), Alternatives, Non-Functional Requirements, Future Improvements, the plan (573-575), and the settings and `.env.example` text.
* **Issue:** The stub itself (lines 294-299) is reasonable. But Milestone 2 appears in about eight places, and the data-egress decision and the `ask()` signature are shaped partly for it.
* **Why it matters:** Milestone 2 decisions will change after the Step A results.
* **Suggested change:** Keep one short Milestone 2 section. Remove the rest from Milestone 1's body, including the `.env.example` and `python-dotenv` mentions until Milestone 2 is designed.

**R3. Logging and the response contract are heavier than a learning tool needs (Major; was a Nit in Stage 5).**
* **Issue:** Each request gets a `request_id`, a JSON log file and a `CLINIC_DEBUG` flag. Log-write failures are caught and warned about. A trace is returned in every response, and a `Trace` model is part of the response. A test checks that default logs hold no question text.
* **Why it matters:** The "why" view already shows the trace to the author. The log file duplicates it and adds a file, a flag, a model and two tests.
* **Suggested change:** Return the trace in the response and show it in the UI. Make the log file optional, or print the trace line to the console only in debug mode. Drop `request_id` unless something uses it.

### New additions that add complexity

**N1. The settings-hash collection name is more machinery than the problem needs (Major).**
* **Scope:** lines 252-258 and 411-432.
* **Issue:** The hash has eight inputs, and the collection name changes whenever any of them changes. The index command lists other `merck19_*` collections and old ones stay on disk. Inputs outside the hash (cutoff, top-k) behave differently from those inside it.
* **Why it matters:** The author is the only user and re-indexes by hand. During tuning, every threshold change makes a new collection and a minutes-long rebuild. That is slow, fills the disk, and makes "unavailable" common during development.
* **Suggested change:** One fixed collection name per scope, with `index.py` dropping and recreating it. Store one small settings record (cleanup version, chunk range, embedder name) in the collection metadata, compare it at startup, and refuse to answer on a mismatch.

**N2. The test-set and eval design is larger than about 50 questions can support (Major).**
* **Scope:** lines 40-45 and 277-292.
* **Issue:** Five categories, a `valid_for` field, a `blind` flag, a second off-book file of about 20 questions, `--calibrate`, separate counts for `see_page`, a false-refusal and false-emergency report, and five pass thresholds on a set where one question is worth 4 to 5 points.
* **Why it matters:** The numbers are placeholders and too coarse for percentage thresholds to mean much, and the author already writes all the questions.
* **Suggested change:** Keep the zero-false-answers rule, the correct-refusal rule and the top-1 count. Report the rest as plain counts without thresholds. Drop `valid_for` unless the full run needs a separate slice list. Fold the off-book questions into `questions.json` as another category and drop the extra file.

**N3. Risky-content handling has grown into four warnings and a new status (Major).**
* **Scope:** lines 33-37, 231-240 and 262-269.
* **Issue:** `table`, `dose`, `continues_next` and `continues_prev` warnings, plus a `see_page` status. They depend on three detectors (table, dose, page-edge) that the document itself says are guesses and have not been measured.
* **Why it matters:** Each detector adds code, tests and false alarms before anyone knows whether the book needs them. `see_page` adds a sixth status, a UI path, a message and an eval rule.
* **Suggested change:** For v1, use one combined "check the book at page N" warning that fires if any of the three detectors fires. Make the spike measure how often each fires. Add `see_page` and the separate cues only if the spike shows real harm.

**N4. The document still sends readers elsewhere (Nit).**
* **Scope:** lines 61, 385-387, 468 and 563.
* **Issue:** References to `concepts_brief.md` section 6, `CLAUDE.md` and `zoom_out_report.md`, plus CLAUDE.md maintenance items (the 50-line trim) in the file plan.
* **Suggested change:** Keep the references as links only. Remove the CLAUDE.md and STATUS.md housekeeping entries from the file plan, since they are project process, not design.

**N5. The file plan is long (Nit).**
* **Scope:** items 1-22, lines 463-571.
* **Issue:** README, `pyproject.toml`, `.env.example`, `.gitignore` and `conftest.py` are listed in detail, and the test plan has ten test files plus a real-PDF file.
* **Suggested change:** Keep the architecture-level file table and give the housekeeping files one line each. Merging `policy.py` and `search.py` into `ask.py` is optional, and only if they stay small.

**N6. The Alternatives section is long (Nit).**
* **Issue:** Alternatives A to H plus a long "Smaller decisions" list.
* **Suggested change:** Keep A, B, C, D, E and G in full. Fold the rest into one line each under the decisions they belong to.

**N7. FastAPI plus Streamlit is justified only by the project's stack rule (Nit).**
* **Issue:** The split forces `/health`, an HTTP client, a timeout and a `test_main.py` for one local user. This is acceptable as a stack choice.
* **Suggested change:** State that it is a stack choice and not a need, so more endpoints are not added.

## What the reviewer says to keep

* Printing stored text only, with no generated text.
* The retrieval-first Milestone 1.
* The spike as a gate.
* The two-flow split.
* `ask()` working without a server.
* The non-goals list, which the reviewer calls strong and well chosen.

## Notes added by the main session

* **R3, N1 and N3 push against decisions the author made on 2026-11-22.** Those decisions came from Stage 5 and were recorded: the author kept the per-question log with best-effort writes (item 10), chose the settings hash in the collection name (item 7), and accepted the continuation cue and the `see_page` path (items 2 and 3). The reviewer ran without the project files, so it could not see the reasons. These are suggestions to weigh, not errors.
* **N1 is a real alternative to item 7, not a bug.** It trades the always-correct name for a startup check against a settings record. The Stage 7 critic report separately raised a partial-index risk, which neither design covers.
* **R1 overlaps with the Stage 7 critic findings in the other direction.** That report asked for more explicit numbers (response time, dose-cut rate, chunk-count arithmetic), while this one asks for fewer numbers in the plan. The two can be reconciled by keeping the numbers that gate a decision in the spike and moving the rest out of the design.
* **The reviewer's claim that "most earlier findings were fixed" rests on the current document only.** The Stage 6 and Stage 7 findings are still unapplied, so the document still has the wrong page example and the check-order contradiction.
