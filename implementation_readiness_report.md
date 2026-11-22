# Stage 9: Implementation Readiness Test (round 1)

* **Target:** `docs/designs/clinic_reference_assistant.md`, detailed implementation range lines 407 to 609
* **Date:** 2026-11-22
* **Reviewers (all three completed):** `egm-implementation-readiness` and `egm-codebase-details` (both against `implementation-readiness-standard.md`), and `egm-style` (no standard). Each ran in a fresh context with only the design document. The project is greenfield, so nothing in the plan could be checked against existing code.
* **Result:** the readiness reviewer's verdict is **fail under the Zero-Decision Rule**. After merging overlaps there are 4 Blockers, 18 Major issues and 12 Nits. Raw counts: readiness 4 Blocker, 10 Major and 6 Nit; codebase details 1 Blocker, 17 Major and 7 Nit; style 5 Major and 8 Nit.

Finding references use the reviewer's own numbering: `R` is readiness, `C` is codebase details, `Y` is style. Line numbers are those the reviewers saw.

## Notes from the main session

* **The first Blocker conflicts with a decision recorded earlier.** Stage 5 decision 8 moved function signatures and per-function tests out of the design and into task notes. The readiness standard asks for the reverse: the plan alone must contain every decision. Both cannot hold in full. The codebase-details reviewer drew a line that may reconcile them: deferring is defensible for numbers the spike will change (chunk rules, thresholds), but not for module interfaces and data schemas that do not depend on spike results.
* **Some library claims come from the reviewers' memory, not from a check.** The codebase-details reviewer gave its confidence on each. The ones that match the main session's own knowledge: NFKC turns "µ" (U+00B5) into the Greek "μ" (U+03BC) and rewrites superscripts; `add` with an existing id does not overwrite in Chroma and `upsert` does; Streamlit puts the script's folder first on the import path; Chroma sends anonymized telemetry by default. The claim that pypdf returns decimal page numbers when a PDF has no labels was not checked. It is plausible, and it matters for the empty-label branch. The spike should confirm it.
* **The Python 3.14 claim is unverified by everyone.** The style reviewer asks that it be stated as unverified. The earlier scratch install ran under 3.14 and reached pypdf only; chromadb was never installed.

## Blockers (merged)

### B1. Module contracts and data schemas are not fixed
*R1, C-B1, partly Y1.*
The plan defers function names, parameters and return types to task notes. Examples: what `search.py` returns (the hit record and its fields), the `policy.py` verdict record, how the settings object is built, what `index.py` exposes. Schemas are never defined: the fields of each `pages.jsonl` record, the `Trace` and `Citation` model fields (only the class names are given), the `/health` response body, and the Chroma metadata key names (the chunk table uses labels such as "doc name" and "page label", not keys). `request_id` and `reason_code` formats are not given. The implementer must invent every interface that crosses a file.
*Suggested change:* add a contract table per file (name, inputs, return type), and fix the data records and key names. Keep spike-dependent numbers out.

### B2. `ask()` cannot express a missing collection, and the wiring is undefined
*R2, C-M7, C-M8.*
`ask(question, collection, settings)` takes a collection, but `unavailable` arises when the collection is missing. It is unstated whether `None` is allowed. How `main.py` passes the collection and the raw-page cache to `ask()` is not stated (global, FastAPI lifespan or app state), and the cache is not in the signature. A collection built after the API started is not picked up without a restart. Eval calls `ask()` directly, so it needs its own way to get the collection and cache. The startup mechanism is not named.
*Suggested change:* fix the signature (including the cache and an absent collection) and the startup wiring, and say that a new index needs an API restart.

### B3. The spike gate has no effect on later tasks and no failure path
*R3, C-M14.*
Slice ranges are empty, the embedder name is "read during the spike", chunk rules are provisional, paragraph-break detection has two alternatives with no decision rule, and the embedder limit may force either a lower chunk maximum or a leading-window embedding (which would change the schema). Build task 3 is the gate, but the plan does not say which later tasks wait on it, what a failed gate changes, or what the gate produces. The spike needs code from later tasks: chunk token counts need real chunks (task 5), the dose, table and page-edge detectors are task 4 code, and the paragraph and sentence checks need the chunker.
*Suggested change:* split the plan into a fully specified spike phase that outputs a decisions record, and a build phase written after the gate passes, or pre-decide the fallbacks. Say where scratch measurement scripts live.

### B4. The rules and detectors are examples, not executable logic
*R4, C-M5, C-M12.*
The dose pattern has an open unit list ("also per kg forms"), no regex, no word boundary and no case rule. Without a boundary, "g" and "L" match inside words such as "5 Lung". Ranges ("5-10 mg") and "mcg/kg/min" are not covered. The rule lists use "phrases like", with no matching semantics (word boundary or substring, adjacency of the urgent term and marker), no apostrophe normalization (curly "can't"), and no list for "my [relative]". Rules look over-broad or leaky: "currently" and "right now" as emergency markers would flag "What drugs are currently used for anaphylaxis?"; r2 would refuse "How should the patient be positioned for X?"; r1's "is it" would catch "I have a question: is this dose adjusted in renal failure?"; "A patient is seizing" has no marker and reaches retrieval. e1 and e2 have no reason codes. The verdict carries "matched text", which is question text and would break the no-question-text rule if it reached the log or trace.
*Suggested change:* put the exact patterns and matching rules in the plan, or record that the implementer authors them and the acceptance criterion is a stated list of test strings. Keep matched text out of the log and trace.

## Major issues (merged)

### M1. `--pages` on the slice breaks the settings-hash name
*C-M1.* `--pages` overrides the slice ranges in settings, and the slice ranges are a hash input, so a collection built with `--pages` gets a different name from the one the API and eval compute. The app then reports `unavailable`. CUJ 6 describes exactly this workflow. Either remove `--pages` or require the ranges to be written to `config.py` first.

### M2. No setting says which scope the API, UI and `ask()` use
*C-M2.* Only the index and eval commands have `--scope`, with no stated default or required status. The unavailable text says `python -m app.index` with no scope. There is no way to switch a running API from slice to full except an unstated restart.

### M3. Page-label fallback and empty-label messages
*C-M3, C-N2, R1 related.* The plan says an empty string means "no label". The reviewer believes pypdf returns the decimal page number when the PDF has no `/PageLabels` entry, so the empty-label branch would never fire unless the plan checks for the entry explicitly. The table, see-page and continues messages use `{label}` with no empty-label variant and would read "page .".

### M4. The table flag has no usable input
*C-M4, R-N17.* The cleanup joins single line breaks inside a paragraph, and the table flag counts short lines. If the flag runs on cleaned chunks, the short-line signal is gone. The plan does not say which text the table check reads.

### M5. Unicode normalization and hyphen handling can change dose text
*C-M5, and Stage 7 finding M4.* "Unicode normalization" names no form. NFKC turns "µg" into "μg" (so a pattern written with U+00B5 never matches) and rewrites superscripts and fractions ("m²" to "m2"), which contradicts "no wording changes". Rejoining "anti-" and "inflammatory" correctly is undecided, and real hyphens ("well-known", "beta-blocker") must survive.

### M6. Chroma usage details are missing
*C-M6, C-N5, R8 related.* Cosine distance is assumed, but Chroma's default is L2, and the setting mechanism differs between versions (no version is fixed). The plan relies on "same id overwrites", which needs `upsert`. No batch size is given (Chroma caps batch size per call, and 12,000 to 30,000 chunks are expected). The embedding function is not defined once for both `index.py` and `search.py`. `PersistentClient` use is not stated. Anonymized telemetry is on by default and is an outbound call in a project that claims all text stays on the machine. The fake embedding function in tests must match the installed Chroma interface, which changes between versions, and no version is pinned.

### M7. Cache lifecycle
*C-M7, R8.* A slice run and a full run both write `data/cache/pages.jsonl`. Overwriting or merging is not stated. A later slice run could overwrite a full-book cache, and a slice cache cannot serve another slice's collection. The cache is not tied to the settings hash. The `pages.jsonl` schema is undefined, and so are the hash algorithm for the PDF, the chunk-number base (0 or 1), and the `--pages` with `--scope full` interaction.

### M8. `/ask` validation and error behaviour
*C-M8, R10.* An empty or over-long question gives a FastAPI 422, not a defined status, and the UI's handling is not stated. Whitespace-only input is not addressed. `ask()` called by eval bypasses the 1,000-character limit. The startup mechanism (FastAPI lifespan, since `on_event` is deprecated) is not named. The `/health` schema and the UI's behaviour when `/health` fails are not given. The "not medical advice" note is "on every answer", and it is ambiguous whether it also shows on non-answer statuses. The commands to start the API (`uvicorn ... --host 127.0.0.1`) and the UI are not in the plan.

### M9. `ui/app.py` collides with the `app` package
*C-M9.* `streamlit run ui/app.py` puts `ui/` first on the import path, so `from app.config import ...` inside it would resolve to `ui/app.py` itself. The UI likely wants the API address from `config.py`. `tests/test_ui.py` importing `ui.app` would also run Streamlit code at import unless guarded, and there is no `ui/__init__.py`. Rename the UI file, or say that the UI never imports from `app`.

### M10. `pyproject.toml` has no contents
*C-M10, R7, R15.* No ruff rules, line length or target version are given, and `ruff format` will rewrite the code to whatever the implementer chooses. Importing `app` from `tests/` needs `pythonpath = ["."]` (tests has no `__init__.py`), and the `realpdf` marker needs registering. Whether `ui/` and `tests/` need package markers is not stated.

### M11. `.env`, `CLINIC_DEBUG` and pinned versions
*C-M11, R6.* `.env.example` implies a `.env` file, but `python-dotenv` is not available in Milestone 1, so nothing loads it and `CLINIC_DEBUG=1` in `.env` has no effect. The README must say to export the variable in the shell. `requirements.txt` pins only the eight direct dependencies "to the version installed", so the versions are unspecified and transitive packages (onnxruntime, tokenizers, numpy) are not reproducible. Whether `python3.12` is installed is not stated.

### M12. Quote-equality threshold and hit@5 inputs are not measured
*C-M13.* The "100% of displayed quotes equal the stored chunk text" threshold is not among the eval summary lines, and eval would need to fetch the stored chunk by id. hit@5 needs PDF pages for the top five, but the trace holds labels (derivable from the id, but not stated). `--calibrate` needs best distances regardless of the cutoff, but `search.py` applies the cutoff with no way to bypass it.

### M13. Build order breaks phase stability
*C-M14, C-M15, R13.* Task 7 builds `eval.py`, which calls `ask()`, but `ask.py`, `policy.py` and `search.py` come in tasks 8 to 10, so task 7 has nothing to call or test without a stub. Task 12 is titled "cutoff tuning, then full-book index" but the cutoff is re-tuned after the full index, so the order is inverted. Slice ranges, the embedder name and the initial cutoff are set in tasks that do not list `app/config.py` as modified. The cache reader and writer are not scheduled to matching tasks. Each task lacks an exit check (the command and expected result).

### M14. The CLAUDE.md and STATUS.md items are not actionable
*C-M16, R5.* Item 1 says "check that ... match", which is not a file-boundary step. CLAUDE.md's Commands lack `python -m app.index`, `python -m app.eval` and `pytest -m realpdf`, its "Approved libs" line omits fastapi, uvicorn and streamlit, and it is already exactly 50 lines. STATUS.md has no template. Creating `.gitignore` before `git init` is an unlisted step.

### M15. Test plan covers only some files
*C-M17, R11.* No cases for chunk boundaries, merge and split rules, id format, page-failure skip, `--pages` parsing or a missing PDF (index); empty or over-long question, `/health` shape or startup with a missing collection (main); `valid_for` skipping or exit codes (eval); cleanup edge cases such as a real hyphen at a line end; or message rendering with an empty label. Chunking edge cases (empty page, a page with one short paragraph, a split after an abbreviation, a dose split at a page break) are not listed.

### M16. Eval definitions conflict
*R11.* The false-refusal and false-emergency counts are defined over questions that "should have been answered (or have no answer)", but refusal and emergency questions are expected to be refused, so their handling is unclear. `expected_status` and `category` are not reconciled. Exit code values and the output format are unspecified, and so is how eval obtains its collection and cache and which scope `--calibrate` uses.

### M17. The question-handoff task is vague
*R12.* The template's sample entries are not given, the slice ranges come from the spike, the roughly 20 off-book questions are not listed (if generated, the generator, content and review step are unspecified), and the file's top-level JSON structure and the allowed `expected_status` values are not stated. Item 20 groups three files with different owners.

### M18. Wording and consistency (style)
*Y1 to Y5.* Speculative hedges ("expected to change", "settled during the spike") name no decision. "chromadb may not support 3.14" is unverified and should be stated as such. "CLAUDE.md requires a test for every new function" appears three times. Placeholder thresholds are written as absolutes without saying which the run enforces (only "any false answer" sets an exit code) or the sample size. The settings table is headed "every number is a starting value to tune" while a column marks values "fixed".

## Nits (merged)

* The log filename `data/logs/ask.jsonl` appears only in the generated-files item and is not a setting; the logger setup and directory creation are not stated (C-N1).
* The unavailable message text differs between line 258 and the message list; mark one as authoritative (C-N3).
* The emergency reason codes are not given (C-N4).
* Relative paths assume the repository root; `.gitignore` omits `.DS_Store` (C-N6).
* `ask.py` needs the dose check, which is in `extract.py`, so it imports pypdf transitively and "only files that touch pypdf import it" is slightly untrue (C-N7).
* The hash input list is duplicated and has no stated serialization; "No" in the abbreviation list will block splits after the common word at a sentence end (R16).
* The question length limit is enforced in `main.py` but not in `ask()` (R18).
* The Milestone 2 stub omits `app/policy.py`; acceptable if intentionally deferred (R14).
* The compile check names no command, and its label says "None" and then lists a check (R20, Y11).
* Filler wording in message text and "Reason:" clauses ("wording is a starting point", "readable by a learner", "prominent error box"); "repair the broken-link artifact" and "provisional chunking rules" are undefined at point of use; "Claude" is used as an actor in a design document; the provenance comment and the closing line duplicate each other (Y6 to Y13).
* Several message texts are awkward ("a situation that is happening"; "This is not the same as no answer in the book").

## Strengths the reviewers recorded

* Exact repository-relative paths for every created file, and a clear delete list ("None").
* A tasks-to-files table in the build order.
* Fixed message constants and an explicit starting-values table.
* The reviewers found the Zero-Decision failures concentrated in function contracts, data schemas, pattern text, config and tooling file contents, and the open spike dependencies.

---

# Round 2: re-check of Phase 1 (the spike)

* **Target:** `docs/designs/clinic_reference_assistant.md`, lines 408 to 478 (the introduction to the Detailed Implementation Plan and "Phase 1: the spike"), after the plan was restructured on 2026-11-22.
* **Reviewer:** `egm-implementation-readiness` only, as the author asked, against `implementation-readiness-standard.md`. It ran in a fresh context and could read the rest of the file for context.
* **Verdict:** not ready. 10 Major and 8 Nit, no Blockers. The reviewer rates no item a Blocker because the author can still approve the plan, but says items 1 to 5 would fail the standard until fixed.
* **Note:** this is the one re-audit the review allows for this stage. A further manual update followed by a re-run would hit the cap, and the remaining findings would be recorded as accepted trade-offs.

## Major

1. **Steps, scripts and shared code do not line up (lines 426-431, 444-458).** Step 4 (paragraph rules A and B), step 5 (hyphen and Unicode listing) and step 9 (timing) have no script. The prototype chunker used in step 6 and in the page-break count is in no file, and no shared module such as `spike/common.py` is listed. No step-to-script map, script invocations, PDF path or output-saving rule is given, and the whole-book scan that picks the inspection pages has no owner. The file list is not exact enough to enforce a write allowlist.
2. **The draft cleanup and draft dose pattern are never defined (lines 428, 442, 454).** `extraction.py` writes "cleaned text" in step 3, but cleanup is only decided in step 5. Step 8 and the inspection-page selection both depend on a "draft dose pattern" that is never given, so page selection and pass rates depend on something the implementer invents. The starting table thresholds exist (line 588) but step 8 does not point to them.
3. **The spike does not measure all of its own outputs (lines 450, 454, 461-472).** Step 5 covers hyphen joining and Unicode normalization only. The link-text repair and whitespace collapse are not checked, and nothing checks that cleanup "never rewrites wording". The design's cleanup had no Unicode normalization step, so step 5 slips a design change into a measurement task, and it is unclear whether "no normalization" is allowed. No step finds the abbreviation cuts or sets a cleanup version string, although the Phase 2 settings table expects both from the spike. Open Questions ask for three measurements with no step: cuts the sentence splitter makes inside dosing text, the false-alarm rate of the "may continue" cue, and dependency size. Required section 8 asks for "page-edge rule and rates", but step 8 only counts cut chunks and never scores the `continues_prev` and `continues_next` rules.
4. **Ground truth is unspecified, so measurements cannot be repeated (lines 439-456).** The dose, non-dose, table and prose sets are labelled by someone not named in step 8, and the reference for judging a "wrong split or merge" (rendered page or raw text) is not stated. The labelled sets are not stored anywhere, yet the numbers must be repeatable. A labels file under `data/` is needed, and `spike_decisions.md` is committed, so it must hold page indexes and short phrases and no book text. The dose recall test is circular: dose passages come from "the dosing pages found in the scan", and the scan uses the pattern under test, so the misses it should measure are never selected. "Appear cut at the page edge" has no definition (if it means "the rule fired", the rule is graded against itself), and "garbled" has no definition or sampling. A 44-page sample probably holds 10 to 20 dose chunks, so "at most 2% cut" allows zero cuts and one cut fails it; the denominator is not stated.
5. **Failure paths exist for only a few steps (lines 446-458, 475).** Only steps 1, 4 and 6 have "if not" branches. Step 3 fails on any empty page although the design accepts empty pages as a non-goal. Step 5 requires a hyphen rule that classifies every case, which no rule can do for "inflam-/mation" versus "anti-/inflammatory", so a fail with no path is likely. Step 8 has no iteration or stopping rule if the dose pattern misses its limits. Step 7 has no path if `upsert` does not overwrite or cosine cannot be configured. Step 1 says "if `python3.12` is missing, stop and ask", but the exit check requires a complete record, and "try the next newer Python, and ask the author" muddles order and authority. The record has no required per-step verdict, and "not measured with a reason" lets any step be skipped. The gate rule does not say which failures force "fail".
6. **Step 6 leaves design choices to the implementer (line 451).** "Or choose to embed only a leading window" does not say who chooses (the design says the author) or how large the window is. Lowering the maximum to 300 while the minimum stays 500 is incoherent, and how the minimum is derived is not stated. The prototype chunker omits the abbreviation and number guard and the merge and short-page rules, so measured chunks may differ from the chunks Phase 2 builds. Whether special tokens count toward the limit is not stated.
7. **Paragraph rule B cannot be evaluated as written (lines 449, 205).** The reviewer recalls that pypdf's default text extraction does not preserve indentation, and that a layout mode exists in recent versions (it believes from 3.17). The extraction mode is never fixed, so rule B's "indented" test may be meaningless. How to choose when both rules pass is not stated, and "at most 1 wrong per 10 paragraphs" needs an aggregate definition (overall or per page). "The first 10 pages of the random sample (in index order)" is ambiguous, and the second reading concentrates pages in the front of the book. It also does not say whether pages 0, 10 and 20 are included.
8. **Step 2 does not settle how "no labels" is detected (line 447).** The reviewer recalls that pypdf's `page_labels` returns decimal strings for a PDF with no `/PageLabels` entry, not an empty string, and does not raise (fairly sure for the latest version). The design says the label is "an empty string when the PDF has none", so the code may need to test for the `/PageLabels` key instead. The plan records the observation but gives no detection rule. Only four anchors are asserted, and duplicate or missing labels across 4,114 pages and the page count itself are not checked.
9. **Step 6 token counting will probably undercount (lines 429, 451).** The reviewer recalls that Chroma's default embedder configures its tokenizer to truncate at 256 tokens, so a plain encode of a chunk returns at most 256 and the share over the limit would show as 0%. The plan should say to disable truncation before counting, and to name the access path to the tokenizer. Download size and time cannot be measured if the model is already cached (reportedly under `~/.cache/chroma/onnx_models/`), so the cache should be cleared or noted first.
10. **Steps 7 and 10 have vague inputs (lines 430, 452, 458).** The five sample queries are not listed, and the embedder used for the test collection (real or fake) is not named. Step 10 gives no rule for finding the table-heavy, dosing and emergency regions or the two overlapping topics, and `slice_pick.py` is described only as "scans". Author approval of the slice is not in the exit check.

## Nits

11. **Conventions (line 415).** A spike has no tests, so `pytest` exits with code 5 (no tests collected), and `pyproject.toml` is only created in Phase 2. The plan should say how the spike handles ruff, pytest and STATUS.md.
12. **Sample count (line 441).** The 44-page sample assumes indexes 0, 10, 20 and the last do not collide with the random 40, and de-duplication is not stated. The random sample depends on the Python version; the record should note it.
13. **Changed criteria (line 444).** The author may change the numeric criteria before the spike, but where the changed values are recorded is not stated. `spike_decisions.md` should record the criteria actually used.
14. **`pip freeze` (lines 446, 463, 626).** Section 1 should say the full `pip freeze` output is pasted verbatim, and that "latest" means the version resolved on the run date.
15. **Step 5 technical remarks (lines 450, 454).** Under NFKC, "µ" (U+00B5) becomes the Greek mu (U+03BC) and "½" becomes "1⁄2"; superscripts also change. The minus sign U+2212 has no compatibility decomposition, so normalization does not change it and it should not be listed as a casualty. NFKC will almost certainly fail the step 5 test, so "NFC or none" is the expected result and the plan should say so. Soft hyphens and other Unicode hyphens are not covered by the hyphen rule, and "pages that contain doses" is not defined as a set.
16. **Step 9 (lines 457-458).** It does not say whether the average is a mean or a median of characters per page, whether model load and warm-up are excluded from embedding time, or that hardware is recorded.
17. **Required sections (lines 461-472).** Section 6 omits the share of chunks over the limit, the tokenizer, and the download size and time, all of which step 6 collects. Section 3 does not require recording failed pages. The format of the "not measured" marker is not fixed.
18. **Exit check (lines 475, 477).** The check passes when the file exists and section 11 holds a decision, including "Gate: fail", while line 412 says Phase 2 starts only on "pass". The exit check should say Phase 1 is complete on either decision and Phase 2 starts only on "pass".

## Chroma and library claims (the reviewer's own knowledge)

* `upsert` overwrites on an existing id (confident).
* Cosine is set at collection creation, by `metadata={"hnsw:space": "cosine"}` in older versions and by a collection configuration in 1.x; the reviewer is unsure which the latest release prefers. The plan correctly leaves it to measurement.
* `client.get_max_batch_size()` exists, as far as it recalls.
* Telemetry is turned off with `Settings(anonymized_telemetry=False)` or the `ANONYMIZED_TELEMETRY` environment variable.
* The embedding-function interface is a callable class taking `input` and returning vectors. Newer versions validate the signature and may require a `name()` method; the reviewer is unsure of the latest details.
* The default model is about 79 MB (ONNX MiniLM-L6-v2), so "about 80 MB" looks plausible.
* Python 3.12 is supported by recent chromadb, pypdf, streamlit and onnxruntime (fairly confident, not checked against a specific release).
