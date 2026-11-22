# Stage 6: Comprehension Test

* **Target:** `docs/designs/clinic_reference_assistant.md` (feature range lines 1 to 406, implementation range lines 407 to 609)
* **Date:** 2026-11-22
* **Reviewer:** `egm-comprehension`, run in a fresh context with only the design document. It read no other file in the project.
* **Result:** no Blockers. 14 Major findings and 7 Nits.

The reviewer's complete result follows. The two paraphrases come first, because they show whether the document stands on its own.

## What this proposes

A local, learning-only lookup tool for the staff of a fictional clinic. It indexes one book, the Merck Manual 19th ed. PDF, from the command line. A staff member types a question. The app returns one stored passage from the book, word for word after a cleanup step, with the document name and page. If the best match is too far away, it says "no answer". Questions that ask for a diagnosis or are about a specific patient are refused by rules, and first-person or current-patient emergencies get a fixed "contact a clinician" reply. Both checks run before any search. Milestone 1 uses retrieval only, with no language model. Milestone 2 later adds an Anthropic model that only picks a chunk ID. Success is measured with an eval run over a question set the author writes, first on a roughly 200-page slice and then on the full book.

## How the existing system works, per this document

The document describes no existing system. This is a greenfield build, and nothing in the repo is described beyond `data/medical_diagnosis_manual.pdf`, `CLAUDE.md`, `concepts_brief.md` and `zoom_out_report.md`, which are referenced but not summarized. The design is a pipeline. pypdf extracts each page into a raw-text cache. A cleanup function and a chunker split pages into chunks of about 500 to 800 characters that never cross a page. Chroma embeds the chunks locally and stores them under a collection name that includes a hash of the settings. When asked a question, `ask()` runs the emergency rules, then the refusal rules, then a top-5 Chroma search. It applies a distance cutoff, flags tables, doses and page-edge continuation, and returns a status-tagged response and a trace. A thin FastAPI layer and a Streamlit UI wrap `ask()`. One JSON log line is written per question.

## Findings

Line numbers refer to the design document as it stood when the reviewer read it.

### 1. Cutoff scale and overlap (Major)
* **Scope:** "Starting settings" (line 424), "Search, the cutoff…" (line 254), and the Goals thresholds (lines 40-45).
* **Issue:** The cutoff is "0.5 (cosine distance)". The design never says whether Chroma's cosine distance is 1 minus similarity, so a reader cannot judge whether 0.5 is strict or lax. The cutoff is also the only gate for "zero false answers". The document says the number is a placeholder, but it does not explain the scale or how the "between the groups" choice is made when the two groups overlap. A reader cannot tell what happens in that case.

### 2. Three page numbers with different bases (Major)
* **Scope:** Goals line 28 versus line 221, and the framing and citation fields.
* **Issue:** "Page label", "PDF page" and "pdf index" are three numbers with different bases. Index 0 gives "i", index 10 gives "1", and PDF page equals index plus 1. Line 221 explains this, but only after the term is used in the Goals, the CUJs and the flow diagram. `expected_pages` in the eval is "1-based PDF page numbers" (line 279). Slice ranges are 1-based PDF pages. `--pages` is also 1-based. The mixing of bases is a likely source of off-by-one errors.
* **Suggested change:** Add one early table showing the three bases.

### 3. Does a `see_page` result count toward the top-1 pass rate? (Major)
* **Scope:** the term "top-1 pass rate" (lines 43, 281, 286) and "hit@5".
* **Issue:** The Goals define top-1 as "the answer the app actually shows is on an expected page and contains the key phrase". Because the app shows only the best chunk, top-1 and hit@5 differ only when the shown result is wrong or is a `see_page` result. The eval section (line 286) says `see_page` counts are shown separately. It does not say whether a `see_page` result counts toward the pass rate numerator. Line 281 implies it does. The reader cannot tell whether a table-with-dose result passes with no quote shown.

### 4. False-refusal and false-emergency counts are ambiguous (Major)
* **Scope:** the "false-refusal and false-emergency counts" definition (line 289).
* **Issue:** The phrase "questions that should have been answered (or have no answer in the book) that were refused or sent to the emergency reply" is ambiguous. It is unclear whether unanswerable questions in the refusal or emergency categories are excluded. Those categories are expected to be refused. The overall "every refusal and emergency case handled correctly" threshold is not tied to a computable metric. Line 396 says precision and recall are deferred. It is therefore unclear what "handled correctly" means beyond status match.

### 5. Emergency markers against false emergencies (Major)
* **Scope:** the emergency rules e1 and e2 (lines 454-456), against line 32 and CUJ 4.
* **Issue:** Rule e2 needs an urgent term and a current-situation marker. The example "My patient can't breathe, what do I do?" has "my patient" and "can't breathe", so it matches. But rule r2 also matches "my patient" plus "what", so the refusal rule overlaps. The order resolves it. But the markers "stroke" and "heart attack" in e2 with markers like "he is" can fire on reference phrasing such as "he is at risk of stroke, what does the book say". The tension is between "lean toward triggering" and the false-emergency count. Line 248 admits tuning is open, but the document does not say who decides the trade-off or the acceptable false-emergency rate. There is no threshold for it.

### 6. The spike gate has no pass or fail criteria (Major)
* **Scope:** "the extraction spike is a gate" (lines 67-73, 583).
* **Issue:** The pass or fail criteria for the gate are never stated. "The author then decides pass or fail" gives no numbers or conditions. A reader cannot tell what counts as meaningful or what failing leads to, for example a re-plan, a different library, or reduced scope. Build task 3 depends on this, and tasks 4 to 12 follow it.

### 7. The embedder is never named (Major)
* **Scope:** the embedder (lines 68, 260, 429).
* **Issue:** "Chroma's default embedder" is never named, and its model is not named either. "Embedder name... read from Chroma during the spike" is part of the settings hash. The design cites an "about 256 word-pieces" limit and "about 80 MB" as unverified. The design's whole retrieval quality rests on this model, yet the reader cannot tell what the model is, or how truncation would silently affect long chunks.
* **Suggested change:** A one-line definition or a link to Chroma's documentation.

### 8. An emergency question can get `unavailable` when the index is missing (Major)
* **Scope:** `ask(question, collection, settings)` (line 533) versus Flow step 0 (line 165) and `search.py` (line 523).
* **Issue:** The flow says `search.py` opens the collection first, and a missing collection stops with `unavailable`, before `policy.py` runs. The "Check order" decision and CUJ 4 say emergency comes first. So an emergency question asked when the index is missing returns `unavailable`, not the emergency reply. Line 173 and the Goals line 32 state "emergency, then refusal, then retrieval". The diagram numbering conflicts with that and could drop a safety reply. The text should say which wins.

### 9. Who opens the collection, and when (Major)
* **Scope:** `main.py` startup (line 538) versus `ask()` taking the collection as an argument.
* **Issue:** It is unclear who calls `search.py`'s open function. Does `ask()` receive an already-opened collection, or open one itself per Flow step 0? If `main.py` opens it once at startup, then a collection built after the API started (the normal case when the author indexes while the API is running) is not detected. Also, `GET /health` is described as returning a collection name, but the collection name is computed by `search.py` from settings. The relationship is not explained.

### 10. What counts as a "dose" (Major)
* **Scope:** the "Dose" detector and the `see_page` rule (lines 265-266, 426).
* **Issue:** The dose pattern is "number plus unit", and the unit list includes bare "g", "L", "kg" and "units". The design does not define what a "dose" is as distinct from any quantity. Text such as "5 L" of fluid, "2 g" of a nutrient, or a lab value would be flagged as a dose. This makes the safety warning noisy, and the spike measures it only later. Also, the "per kg forms" is not specified.

### 11. What a chunk stores, and how raw page text is looked up (Major)
* **Scope:** "What a chunk stores" (lines 209-221) versus the response `citation`.
* **Issue:** The table lists id, document, doc name, pdf index, page label and flags. It does not list the stored chunk's location in text, such as the chunk number, even though the id embeds it. It also does not say how the "raw page text" is looked up. The lookup presumably uses pdf index to read the cache. This is implied but never stated. The cache `pages.jsonl` format is not specified either, though it is the "single source of raw text".

### 12. The slice index and the full index share one cache file (Major)
* **Scope:** indexing and the cache (lines 153, 518, 221).
* **Issue:** The cache is written by `index.py` and also loaded by `extract.py`. When a slice index is built and then a full index is built, both write to the same `data/cache/pages.jsonl`. It is unclear whether the cache is overwritten, merged, or keyed by scope. If the slice overwrites the full cache, the API serves wrong raw text for ids from the other collection. The settings hash covers the collection but not the cache.

### 13. The `see_page` path drops warnings, and the only way to read the text is the raw page (Major)
* **Scope:** the "Dose without a table" row against the `answer` status (lines 233-234, 268).
* **Issue:** The `answer` status warnings list contains `table`, `dose`, `continues_next` and `continues_prev`. The text on line 266 does not say what happens when the best chunk is table-like with a dose AND the user needs the quote. It simply gets no quote. The only way to read the actual text is the raw page expander, which shows a whole page of garbled text. Also, the `see_page` response omits `warnings`, so the page-edge cues are dropped on that path, while line 269 says cues "can combine with the other warnings".

### 14. "Verbatim" is trivially measured, and cleanup can change characters (Major)
* **Scope:** Overview and Goals, "verbatim after a documented cleanup step" (lines 11, 223-225), against the Goals metric "100% of displayed quotes equal to the stored chunk text" (line 44).
* **Issue:** The metric is trivially true because the app prints stored text. The real risk, that the stored text differs from the book, is not measured by any listed metric. The document says the quote is "verbatim", but the cleanup function includes Unicode normalization (line 513), which can change characters such as ligatures, "µ" and minus signs in doses. Line 225 says it "never rewrites wording", yet the cleanup also joins lines and rejoins hyphenated words. A hyphenated compound split across a line, such as "beta-" followed by "blocker", would lose its real hyphen. This matters for dose text.

### 15. The brief is referenced but not explained (Nit)
* **Scope:** "Step A" and "Step B" (lines 13-16) and "the brief" (line 579).
* **Issue:** The terms "Step A/B" are used as aliases for the milestones, but "the brief" and "concepts_brief.md" are only mentioned in the resources list. Task numbers in "Build order" come "from the brief", which a fresh reader cannot see.
* **Suggested change:** Say that the brief is a separate file and give its path inline at first use.

### 16. Project jargon is not defined at first use (Nit)
* **Scope:** `CLAUDE.md`, `STATUS.md`, "task notes", "build step", "spike".
* **Issue:** These are project-specific. `CLAUDE.md` is described only through its rules. "Task notes at the start of each build step" (lines 307, 409) has no location or format. "Spike" is used throughout and defined only by its checklist in Open Questions, not inline at first use (line 47 and earlier). "The author approves" and "Claude supplies the template and then stops" (line 563) assume the reader knows Claude is the AI coding assistant doing the build and the author is the human.

### 17. Over-length and empty questions have no status (Nit)
* **Scope:** "Settings hash" (line 258) and "Question length limit" (line 430).
* **Issue:** The question length limit of 1,000 characters is in the settings table, but behavior above it is stated only as a validation on `/ask` (line 538). The response for an over-length or empty question is not in the status table, so a reader cannot tell what the UI shows. There is no status for it.

### 18. "Nine files" could be read as the whole project (Nit)
* **Scope:** Goals line 47, "nine files... eight under app/ plus ui/app.py".
* **Issue:** The table lists eight files under `app/` besides `__init__.py`. The count is right, but the listed Target Files section adds many other files. The phrase "flat layout of nine files" could be read as the whole project.
* **Suggested change:** Clarify "nine source files".

### 19. The page-label example contradicts the stated anchors (Nit)
* **Scope:** line 222 and the Goals "p. 91 (PDF page 100)".
* **Issue:** The label example in the Goals, "p. 91 (PDF page 100)", is inconsistent with the stated anchors. Index 10 gives label "1" and so PDF page 11, which means label 91 would be PDF page 101, not 100. The example is only illustrative, but it contradicts the anchors as written and could confuse the offset. Index 20 gives "11", so the offset is a constant 10, and 91 maps to 101.

### 20. `trace` is used before it is defined (Nit)
* **Scope:** the "Why" view and `trace` (lines 39, 240, 275).
* **Issue:** "Trace" is defined only by its content in the logging section, which comes after it is first used in the response table. The log fields and the trace fields are said to be "the same data (without the time)". The trace is also said to include the top chunks with distances, but the response table omits the question length. Minor, but define `trace` at first use.

### 21. "Near-miss", "blind" and "valid_for" are used before they are explained (Nit)
* **Scope:** "blind" and "near-miss" questions (lines 40, 279).
* **Issue:** "Near-miss" is described as an answerable question category. Its meaning (a question with a similar passage elsewhere in the book, or a paraphrase) is never defined. The terms "blind", "near_miss" and "valid_for" are used in the denominator definition before they are explained.

## Notes added by the main session

These were checked against the design after the report arrived.

* **Finding 19 is a real error.** The design's example "p. 91 (PDF page 100)" is wrong. With the label "1" on PDF page 11, PDF page equals printed page plus 10, so printed page 91 is PDF page 101. The same wrong example is in Goals and in the framing and citation text.
* **Finding 8 is a real contradiction.** The "Two flows" diagram opens the collection (step 0) before the rule check (step 1), so an emergency question asked while the index is missing would get `unavailable` instead of the emergency reply. The check order stated elsewhere says emergency first.
* **Findings 9 and 12 are real gaps.** The design does not say whether the API notices a collection built after it started, and the slice and full scopes share one cache path.
* **Finding 14 has a basis.** The cleanup does join hyphenated line breaks, and a real hyphen at a line end ("beta-" then "blocker") would be lost. Rejoining only when the next line starts in lowercase does not prevent that.
* **Findings 15 and 16 partly reflect the reviewer's isolation.** The reviewer did not read `CLAUDE.md` or the brief, so terms defined only there look undefined. That is the point of the test, but a project-aware reader would not trip on them.
