# Stage 5: Initial Zoom Out Review

* **Target:** `docs/designs/clinic_reference_assistant.md` (full file, lines 1 to 630)
* **Date:** 2026-11-22
* **Reviewers:** `egm-zoom-out` (simplicity and scope) and `egm-inventive-catalyst` (trade-offs accepted without examination). Each ran in a fresh context with only the design document. Neither read `CLAUDE.md` or `concepts_brief.md`.
* **Result:** no Blockers. 14 Major findings and 7 Nits before merging. After merging overlaps, 12 distinct issues remain, listed below.

Severity key: Major (should change or be decided before building), Nit (small fix or optional).

## Where the two reviewers disagree

* **Milestone 2.** Zoom-out says the design specifies Milestone 2 in more detail than it can justify before Step A is measured, and wants it cut to a short stub. Inventive-catalyst wants it to grow: on an API failure, fall back to the Step A answer instead of returning `unavailable`.
* **Logging.** Zoom-out says the logging is heavier than a learning tool needs (request id, hash and length, per-stage timings, a log file and the trace in each response). Inventive-catalyst says logging should be a best-effort side task, so that a failed log write cannot break an answer.
* **Refusal rules.** Inventive-catalyst wants extra safety layers around the rule check. Zoom-out wants less machinery overall.

These are decisions for the author, not facts either reviewer can settle.

## Merged findings

### 1. Chunk size and storage are fixed before the embedder's limit is known (Major)
*Raised by both reviewers.*
* **Issue:** Chunks are 500 to 800 characters. The design itself says Chroma's default embedder reportedly cuts input at about 256 word-pieces and that this is unverified. If true, the end of a large chunk is never searched, while the whole chunk is still shown. Dosing text near the end of a chunk would not influence matching. Two other assumptions are also unverified: that Chroma accepts long text in metadata, and that pypdf gives usable paragraph breaks.
* **Why it matters:** Silent truncation corrupts the retrieval baseline before it is measured.
* **Suggested change:** Make the spike an explicit gate. Measure the token count of real chunks with the embedder's tokenizer and report the share over the limit. Mark the chunk rules and schema provisional until the gate passes. If many chunks exceed the limit, lower the maximum size, or embed only a leading window while still storing and quoting the whole chunk.

### 2. A page-bounded chunk can show half a dose as a clean quote (Major)
*Raised by both reviewers.*
* **Issue:** A passage cut at a page break is shown as if it were whole. The dose warning only looks at the chunk shown, so a dose or qualifier on the neighbouring page is missed. The Alternatives that would avoid this (cross-page chunks, overlapping windows) were rejected on their weakest forms.
* **Why it matters:** This is the harm the product exists to prevent: a partial dose or missing contraindication presented as the book's answer.
* **Suggested change:** Keep page-bounded chunks for retrieval and citation, but show "passage may continue on the next page" (or "from the previous page") when a chunk ends without a sentence end or starts without a paragraph start. Optionally show the neighbouring chunk as a separately cited block. Alternatively, make the spike's count of page-break cuts on dosing pages a go or no-go test for page-bounded chunks. The continuation check relies on the same unreliable paragraph and sentence detection, so it will give some false flags.

### 3. Table and dose warnings may miss the riskiest content (Major)
*Inventive-catalyst.*
* **Issue:** The dose check is a number-plus-unit pattern and the table check is two thresholds. A garbled dosing table that misses either check is shown as a clean quote, in the content type where an error costs most. This is unmeasured.
* **Suggested change:** Treat "table-like and dose-like" (or any table-flagged chunk on the page) as a stricter path: show "see page N", with the raw text behind the expander and no inline quote. Keep inline quoting for non-table chunks. Re-assess after the spike measures real table extraction.
* **Trade-off:** More "check the book" outcomes reduce usefulness, and both detectors still have misses.

### 4. The "I don't know" cutoff is the only gate (Major)
*Inventive-catalyst.*
* **Issue:** One global distance cutoff of 0.5 controls both "answer more questions" and "never answer an unanswerable one". The design says distances shift with corpus size. About 25 unanswerable test questions cannot tune it reliably, yet the zero-false-answers goal depends on it. Nothing covers a paraphrase that scores below the cutoff but is off-topic.
* **Suggested change:** Add a second, cheap check that does not rely on embedding distance, for example that a rare content word from the question appears in the chunk, or a margin test between the top-1 and top-2 distances. Calibrate the cutoff with a larger set of obviously off-book questions as well as the hand-written ones.
* **Trade-off:** A word check can reject legitimate paraphrases ("blood thinner" versus "anticoagulant"), which is the case the embedder is meant to solve. A margin rule behaves oddly when the book repeats facts.

### 5. The rule check can miss, and a miss still returns a book passage (Major)
*Inventive-catalyst, with a related Nit.*
* **Issue:** The design says a missed rule cannot produce a diagnosis because the app only prints stored text. That is incomplete: a stored passage on a diagnostic topic, returned to a patient-specific question that slipped past the rules, still works as an advisory answer. A missed emergency gets a book quote, not the emergency reply. Common words such as "he is" and "right now" are used as emergency markers, and there is no stated limit on false emergencies for legitimate questions.
* **Suggested change:** Add a broad, high-recall person-or-patient check that does not need the refusal rules to match. When it fires and no rule fired, still answer, but with a fixed banner saying the passage is general reference only. In Milestone 2, let the model also return a "question is about a specific person" flag that can only add caution. Add the legitimate-lookup list to the eval as a counted category (false-emergency and false-refusal counts), so the lean toward triggering is measured.
* **Trade-off:** A broad banner will fire on many legitimate lookups and users may learn to ignore it. A model flag in a safety path must fail closed.

### 6. The pass criteria do not measure what staff will see (Major)
*Zoom-out, with a related Nit from inventive-catalyst.*
* **Issue:** Milestone 1 shows only the top-1 chunk, but the one numeric quality threshold is hit@5 of at least 70%. The judge checks the shown page, but no threshold is set on it, so the gate could pass while most displayed answers are wrong. The hit@5 denominator differs: Goals say "answerable", while `eval.py` uses "answerable and near-miss". Separately, 20 answerable questions give a wide error band (one question is 5 points), and the author writes them from the pages being indexed, which favours passing.
* **Suggested change:** Add a threshold on the shown answer being correct for answerable questions (top-1 pass rate). Keep hit@5 as a diagnostic and use one denominator everywhere. Add a small second set of questions written without looking at the chunks. Treat 70% as a placeholder until the baseline is measured.

### 7. Index rebuild rules are described two ways and rely on memory (Major)
*Inventive-catalyst and zoom-out.*
* **Issue:** The collection name carries only the cleanup version, but Rollout and Rollback says changing chunk size or the embedder needs a manual `--rebuild`, with only a README sentence as the safeguard. Changing chunk size or the abbreviation list leaves stale chunks quietly, and eval results become unrepeatable.
* **Suggested change:** Pick one rule. Either derive the collection name from a short hash of the settings that affect indexing (chunk range, cleanup version, embedder name, PDF hash), and have `search.py` return `unavailable` with "index built with different settings, rebuild" on a mismatch, or always rebuild and drop the version suffix. The first is a few lines and much smaller than the deferred manifest.
* **Trade-off:** Any hashed setting forces a rebuild, which could take minutes to tens of minutes on the full book.

### 8. The detailed plan goes into implementation weeds (Major)
*Zoom-out.*
* **Issue:** Items 9 to 17 list helper-level function signatures (`file_sha256`, `make_chunk_id`, `collection_ready`, `best_within_cutoff`, `question_fingerprint`, `build_citation`, `build_framing`, `warnings_for`, `write_cache`), batch sizes, the cleanup order and per-function test lists.
* **Why it matters:** The architecture is buried and details the spike will probably change are locked in.
* **Suggested change:** Keep the file table, data flow, response contract and eval contract. Move signatures and per-function tests to task-level notes written when each build step starts.

### 9. Milestone 2 is designed in detail before Step A exists (Major, disputed)
*Zoom-out raises it; inventive-catalyst argues the other way.*
* **Zoom-out:** The `unavailable` status for API failure, the settings, the `--mode` flag, the eval comparison and the data-egress decision are designed now, though they depend on Milestone 1 results. Reduce Milestone 2 to a short stub: the goal, the "model picks an ID only" rule, and the data-egress decision. Keep `unavailable` in v1 only for a missing index.
* **Inventive-catalyst:** On an API failure, fall back to the Step A top-1 answer labelled "retrieval only, selector unavailable", instead of returning `unavailable`. That makes the model step strictly additive. Two paths that can give different answers complicate the trace and the eval, and the author may prefer a hard failure so a degraded answer cannot be mistaken for the model's judgement. If so, record it as a decision.

### 10. Logging and the response contract are heavier or looser than needed (Nit)
*Zoom-out and inventive-catalyst.*
* **Zoom-out:** Drop the per-stage timings and the question fingerprint until a real need appears. Return the trace and write it as one JSON line.
* **Inventive-catalyst:** Treat logging as best-effort: a failed log write is swallowed and counted, and building the trace is kept separate from writing it. Add a counter or startup check so a broken log is noticed.
* **Both:** The response models live in `ask.py`, which `main.py` and the UI also depend on. Note that `main.py` imports them from `ask.py` and move them to their own small module if `ask.py` grows. That would break the nine-file count, so it is an author decision.

### 11. Raw text is stored in three places (Nit)
*Zoom-out.*
* **Issue:** Raw page text sits in the cache, in Chroma metadata and in every answer response, and whether Chroma accepts long metadata is a guess.
* **Suggested change:** Make the cache the single source. Store only the PDF index and the cleanup version in Chroma, and look raw text up on demand for the "Show raw text" expander.

### 12. The document reads as a conversation, not a standalone design (Nit)
*Zoom-out.*
* **Issue:** "Everything else comes from `concepts_brief.md` section 5" sends a fresh reader to another file for the reasoning. "Your approval" assumes one known reader. Seventeen alternatives, several on small choices (file layout, PyMuPDF, slice choice), dilute the main decisions.
* **Suggested change:** Restate the few decisions that matter, one line each. Use neutral wording such as "requires approval". Keep Alternatives A, B, C, D, G, L, M and P as full entries and fold the rest into one line under the decision they belong to.

## Checked and fine

* **Reuse:** the project holds no source code, so nothing is duplicated.
* **Retained as sound by the reviewers:** printing stored text and choosing a chunk ID instead of generating, the two-flow split (indexing versus asking), `ask()` working without a server, and deferring heavier retrieval libraries.
* **FastAPI, Streamlit and httpx.** Zoom-out noted that two processes for one local user are only justified by the stack rule in `CLAUDE.md`, which it did not read. `CLAUDE.md` does list FastAPI, so the reviewer's condition is met.
* **Unchecked by the reviewers:** claims about `concepts_brief.md` ("eleven decisions"), since neither read it.
