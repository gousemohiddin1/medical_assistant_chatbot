# Concepts Brief: Clinic Reference Assistant v1 (single-fact lookup over one large medical reference book)

**Author:** Gouse Mohiddin Sheik
**Date:** 2026-11-22
**Mode:** BRAINSTORM

## Reviewer Status

| Lens | Status |
| --- | --- |
| egm-design | completed |
| egm-codebase-details | completed |
| egm-zoom-out | completed |
| egm-comprehension | completed |
| egm-implementation-readiness | completed |
| egm-structural | completed |
| egm-inventive-catalyst | completed |

Caveats. No reviewer ran code or opened the PDF, so every claim about pypdf, Chroma and the book's extraction quality is an assumption to confirm in the first spike. The codebase-details reviewer states its pypdf and Chroma points come from its own knowledge and that key names vary by version. The inventive-catalyst reviewer was not given the (a)-(g) list, so its points are mapped to those items by the synthesizer.

---

## 1. Overview

**Concept.** A local learning app for fictional clinic staff. It answers one kind of question: "what does this book say about X?" The answer is one passage from `data/medical_diagnosis_manual.pdf` (Merck Manual, 19th ed., 4,114 PDF pages), quoted word for word, with the document name and page. If nothing in the book supports an answer, it says "I don't know". It never answers from model memory. Symptom-based or patient-specific questions are refused by a rule check that runs before retrieval. Emergency-type questions get a "contact a clinician / emergency services" reply. Dosing appears only as a quote with its citation. The UI shows a "not medical advice" note. Cross-document synthesis is out of scope.

**Facts about the book that shape the design.** Text-based (40 sampled pages all had text). Page labels exist: front matter uses roman numerals, in the body, printed page 1 is PDF page 11 (counting PDF pages from 1). Extracted text has artifacts: link text split across lines, words split across line breaks. Tables and dosing content may extract badly. Extraction runs at about 0.03 s/page (about 2 minutes for the whole book). The book is copyrighted: local use only.

**Decisions already made (not re-opened here).** pypdf; Chroma's built-in embedder; printed page when labels exist, else "PDF page N"; build on a ~200-page slice first; gitignore `data/` and the Chroma folder; rule-based pre-retrieval check for symptom/diagnosis questions. Success is measured on ~20 answerable questions (including near-misses) and ~10 unanswerable ones.

**Overall finding.** All seven lenses treat the concept as well scoped. The risks are in how the safety claims are enforced, not in infrastructure. The main shared conclusions:

1. The verbatim guarantee must be enforced in code, not by a model instruction. The strongest form is selection: the model (if used at all) returns a chunk or span id and code pulls the quote from stored text, so the quote is verbatim by construction.
2. "Verbatim" needs a written definition, because the book's extracted text is messy.
3. The cheapest test of the whole idea is retrieval alone, measured on the question set before any LLM exists.
4. The three non-answer outcomes (emergency, refusal, "I don't know") need a fixed precedence and fixed message text.
5. The repository has no written spec: `CLAUDE.md` points to a `design_draft.md` that does not exist.
6. Without a per-answer decision trace and a runnable eval, a learner cannot tell why an answer happened or whether a change made things worse.

---

## 2. Analysis

Findings are deduplicated across lenses and grouped by the focus items (a)-(g), then by cross-cutting items. Severity: Blocker (cannot start or claim success without a decision), Major, Nit.

### (a) Verbatim-quote enforcement

**Blocker: "verbatim" is undefined against messy extraction.** Cleaning text (joining split words, fixing link lines) means a displayed quote is no longer identical to what the PDF holds. Not cleaning it shows artifacts to users and makes a substring check fail on every artifact. Flagged by comprehension, structural, implementation-readiness, design, inventive-catalyst, codebase-details.

Points of agreement:
- Define verbatim operationally: the displayed quote is a contiguous substring of one stored chunk's text, after one documented, deterministic `normalize()` (Unicode normalization, whitespace collapse, hyphen-at-line-break joining, ligature and quote/dash normalization, repair of the " ," link artifact). Apply the same function at index time and at check time. Do not fuzzy-match; fuzzy matching defeats the purpose and lets small hallucinated numbers through. Say in the design draft and UI: "verbatim after whitespace and artifact cleanup", with the raw page text available behind an expander.
- Prefer selection to generation (codebase-details, design, inventive-catalyst): number the retrieved chunks (or sentences); the model returns an id, not text; code extracts the quote and citation from stored text and metadata. If the model does return quote text, verify it is a substring of the chunk. A failed check falls back to showing the retrieved chunk verbatim with its citation, or "I don't know", and is logged. Never display unverified model text.
- Dosing numbers: every digit sequence and unit in an answer must appear in the quoted span, else reject (codebase-details).
- Quote shape: one contiguous quote from one chunk with a length cap (codebase-details suggests about 600 characters). A cap can cut a table or list; decide whether to extend to the sentence or list boundary or show the whole chunk.

Open choice (inventive-catalyst, structural): keep two stored forms per chunk, raw text (what is quoted) and normalized text (what is searched), versus one cleaned form. Two forms add mapping-bug risk but keep the quote tied to the source. Needs the owner's decision.

**Free-text leak.** The one-line framing is the only place a model writes prose, so it is the only place "never from model memory" can break. Options: drop it in v1; replace it with a fixed template ("From <document>, page N:" or "This passage on X states:"); or, if generated, require every number and drug name in it to appear in the quoted passage, else discard it. No framing for dosing or treatment passages (inventive-catalyst).

**Dosing and tables.** pypdf is expected to extract tables as run-together lines with interleaved columns, so a dose can pair with the wrong drug while the quote still verifies. Detect table-like or low-quality chunks (letter ratio, share of very short lines, digit density) and flag them in metadata. Options for flagged chunks: show with "extraction may be unreliable, check the book page", or (codebase-details' safer default) give no dosing answer from flagged chunks in v1 and return "see page N". Add at least 2-3 dosing/table questions to the test set.

### (b) Retrieval quality on 4,114 pages with a weak embedder

- The default Chroma embedder is, per codebase-details, all-MiniLM-L6-v2 via ONNX with a window of about 256 word-pieces; text beyond it is silently truncated. Keep chunks to roughly 500-800 characters (150-200 words). It is weak on clinical vocabulary, and the book has many near-duplicate passages (repeated "Treatment" sections, the same drug in several chapters). Passing 20 questions on a 200-page slice says little about 4,114 pages (design, zoom-out, inventive-catalyst, codebase-details).
- **Blocker: the "I don't know" threshold is undefined** (implementation-readiness). It needs an explicit distance metric (Chroma defaults to L2; set cosine explicitly at collection creation; the exact setting key differs across Chroma versions), a tuning procedure on the answerable and unanswerable sets, and a re-tune after the full index because distances shift with corpus size. Threshold, metric and top-k (start near 5) belong in config and in the index config.
- Distance is a weak "unsupported" signal. Add a second gate: the model's decline, or its choice of no chunk. Log which gate fired separately.
- Report the false-answer rate (answered when it should say "I don't know") separately from the false-"I don't know" rate. For a medical tool, tune toward more "I don't know".
- Chunking: no chunk crosses a page boundary in v1, so every citation maps to exactly one page; a passage spanning two pages is cited to the page where it starts. Split by paragraph within a page, target size in config.
- Strip running headers and footers (lines repeated on many pages) from the search text; keep the original for display. Exclude or down-weight the book's index and appendix pages via metadata, since they match many queries (codebase-details).
- Optional boosts that need no new library, add only if the retrieval-only eval shows failures: a keyword check that key query terms appear in the chunk (design); a plain-Python lexical rerank; prepending the section heading path to each chunk; using the PDF outline and printed index (pypdf can read an outline) to narrow candidates before the embedder ranks them (inventive-catalyst). Heading detection from plain pypdf text is heuristic; the outline is the safer source if present. BM25 (`rank_bm25`) or a reranker would need a new library: ask first.
- Near-miss questions are the hardest test; include cases where the right page sits next to a wrong one.

### (c) Pre-retrieval refusal check

Consensus: rule-based is right for v1 (cheap, deterministic, unit-testable). An LLM classifier adds cost and non-determinism and cannot be tested the same way; log misses as data for a later classifier.

Problems to design around:
- **False positives.** "What are the symptoms of measles?" is a valid lookup in a diagnostic manual. A bare "symptom" keyword rule would refuse much of the book's content.
- **False negatives.** Paraphrases, misspellings, third-person phrasing ("my mother is 70 and has chest pain"), and other languages will pass.
- **Rule shape** (design, zoom-out, inventive-catalyst, codebase-details): key on person reference combined with a request for a conclusion ("my patient", "I have", "he/she has", ages with symptoms, "should I", "do I have", plus "what is it", "diagnose", "what could this be", "what is wrong with"). Never key on disease names. Allow third-person, book-centred phrasing. Patterns live in one readable data file, each with a name and reason code; the check returns the rule name and matched text so a refusal is explainable. Normalize case, punctuation, Unicode and spacing before matching.
- **Safety honesty.** State that the gate is a coarse first filter, not a guarantee and not a defence against deliberate evasion. The real safety layer is that output is only ever a verified quote, so a diagnosis cannot be generated even when a rule misses. If an LLM step exists, its prompt also instructs it to decline patient-specific content, and the log records which gate fired.
- **Testing.** Pair every rule with a reference-style and a patient-style phrasing of the same topic. Include at least 10 legitimate lookups using words like "symptoms of" and "treatment of" as false-positive checks. [Precision/recall reporting is deferred to section 6; v1 uses a pass/fail table per question plus hit@5.] Report refusal precision and recall. Refusal and emergency cases belong in the eval set as well as in ordinary pytest tests.
- **Precedence (Major; structural, comprehension, design, codebase-details).** One ordered rule and one verdict enum: EMERGENCY, then patient-specific or diagnosis refusal, then retrieval, then "I don't know". Open sub-questions: is "what is the treatment for anaphylaxis" or "signs of a heart attack" a lookup or an emergency? A safe default from codebase-details: emergency cues in first-person or current-patient phrasing trigger the emergency reply; neutral reference phrasing is answered from the book. Decide, document and put examples in the test set. Also decide whether an emergency question ever gets a book quote (structural recommends no).
- Messages are fixed constants used by API, UI and tests; the model never writes them. The three messages must look different: "I don't know" says the reference does not support this; a refusal says why and suggests rephrasing as a general reference question where possible; the emergency message is short and prominent. An optional "redirect" ("I can't assess a person; I can look up what the reference says about X") only when the topic is easy to extract.
- When unsure, refuse; never answer.

### (d) Is the Anthropic call needed in v1?

The lenses that addressed it agree: the retrieved chunk already is the verbatim quote, and the citation comes from metadata. Retrieval-only output meets the stated spec and is the safest design, because a model cannot hallucinate anything. The model's remaining jobs are choosing among top-k chunks, trimming to relevant sentences, and the framing line; only the first two are material.

Recommended staging (design, zoom-out, comprehension, inventive-catalyst, codebase-details):
- Step A, no LLM: rule check, top-k, threshold, return the chunk with citation, or "I don't know". Runs offline at no cost. Measure on the full question set.
- Step B, one structured Anthropic call: input top 3-5 chunks, output JSON (chunk or span id, decline flag, optional constrained framing), temperature 0, low `max_tokens`, model id pinned in config and logged. Code does the extraction and verification. Compare against Step A on the same questions. [Updated 2026-11-22: the original advice was to drop it if it does not beat the threshold-only baseline. The author has made Step B a planned Milestone 2, because learning the Anthropic API is a goal, so it is built and compared, not dropped.]
- The model acts as selector or verifier, never author.
- The stack lists the Anthropic API and the user is learning. If learning the API is a goal, that justifies Step B; say so rather than present the call as a requirement of the idea.
- Data flow (codebase-details): Step B sends copyrighted book chunks to Anthropic, so book text leaves the machine. Probably acceptable for personal use; state it in the design draft. Step A keeps all text local.
- Failure handling: use the SDK's built-in retry via `max_retries` plus a timeout; classify errors (auth, rate limit, timeout, overloaded). An unavailable service shows a distinct "service unavailable" message, never "I don't know", and never a partial answer.

### (e) Indexing design

- **Page labels.** Read labels from pypdf per page (`reader.page_labels` per codebase-details; verify in the installed version) rather than computing "minus 9"; treat the offset as a test assertion, since it may break in appendices or the index. Store `pdf_page` (1-based) and `page_label` in metadata; empty string, not None, for a missing label (Chroma metadata accepts only str, int, float, bool). One function is the sole source of the citation label. Test on a front-matter page, the first body page, a late page, and a page with no label. Always show both numbers (for example "p. 91 (PDF 100)") so "p. 45" is never confused with "PDF page 45".
- **Resumable and idempotent.** Deterministic chunk ids such as `{doc_hash}:{pdfpage}:{n}`; upsert; explicit batches (a few hundred chunks; Chroma has a maximum batch size); on resume skip existing ids. Indexing is a CLI (`python -m app.index path.pdf --pages 1-200`), not a request handler.
- **[Deferred to section 6 (Later). v1: name the collection and rebuild when settings change.] Manifest and integrity gate** (codebase-details, implementation-readiness): record file sha256, page count, chunk count, pages with empty or very short text, pypdf/chromadb/embedder versions, normalization version, chunk parameters, metric, threshold, page range, and an `indexed_complete` flag set only at the end. The query path refuses to run with a clear message if `indexed_complete` is false or the hash does not match the PDF. Expose it via status endpoint or UI.
- **Inspectable extraction.** Cache extraction output to a gitignored JSONL so re-embedding does not re-extract and extraction problems can be read directly. Emit extraction stats (characters per page, share of very short lines, share of single-character tokens, table-like page count) and dump a small gitignored sample of about 10 pages for human review.
- **Index versioning.** Name collections by content (for example `merck19_slice_v1`, `merck19_full_v1`). [Refusing to query on a config mismatch is deferred to section 6; v1 rebuilds when settings change.] Refuse to query an index whose config differs from the current one. Moving from slice to full is a full rebuild, not an append. Pin the Chroma version and pass the embedding function explicitly so the choice is visible and swappable.
- **Chroma specifics** (codebase-details, to verify): `chromadb.PersistentClient(path=...)` with `get_or_create_collection`; the first use of the default embedder downloads an ONNX model (about 80 MB) to a cache folder, needing network once; set anonymized telemetry off; chromadb pulls in a heavy dependency tree (onnxruntime, tokenizers, huggingface hub, numpy), which should be mentioned when asking approval.
- **Process boundaries.** Only one process opens the store for writing; index with the API stopped; the API process queries.
- **Cost.** About 12-30k chunks (estimates from design and codebase-details); CPU embedding takes minutes to tens of minutes (not measured).
- **Upload.** The concept says "staff index a PDF", which reads as an upload feature. With one book, zoom-out, structural, comprehension and codebase-details say v1 has no upload: indexing is a local command against a configured path. Keep `document_name` in metadata and citations so a second book later needs no schema change.

### (f) The ~200-page development slice

Agreement: a single arbitrary chapter, or the first ~200 pages, makes retrieval look easier or tests the wrong things. The first 200 pages are mostly front matter, roman labels and the table of contents (codebase-details). A slice may also lack tables, dosing and emergency content.

- Choose deliberately and record the page ranges in config; the question file is tied to it.
- Must include: ordinary prose, at least one table-heavy region, at least one dosing passage, one emergency-related section, overlapping neighbouring topics, and a few pages that exercise page-label handling (front matter), plus some back-matter index pages if you want to test exclusion.
- Proposals: a contiguous 1-2 chapter block plus 2-3 distractor slices of about 20 pages (design); several spread-out ranges such as 5 x 40 pages or 3-4 x 20 pages across sections (inventive-catalyst, codebase-details); slice plus about 500 unrelated pages as padding to approximate scale (inventive-catalyst). Non-contiguous slices break the table of contents and cross-references, so any heading-path logic must tolerate missing parents.
- The slice is a parameter, not a code path.
- Write answerable questions by hand from the slice's actual text; a model-generated set could leak model memory into the test.
- Unanswerable questions: some genuinely absent from the whole book, some present in the book but outside the slice. Each question records which index it is valid for (slice, full, both); slice-limited ones flip to answerable on the full index and are relabelled.
- Plan the full-book run as a named milestone with the same questions and a re-tuned threshold. Extraction is quick; embedding is the slow part. Consider timing the first 200 pages and extrapolating before the full run.

### (g) Observability for a learner

- **Decision trace** (codebase-details, rated Blocker): every request gets a `request_id` and one structured JSON-lines log record via stdlib logging: route (`refused_diagnosis`, `refused_emergency`, `no_retrieval_hit`, `llm_declined`, `quote_verification_failed`, `service_unavailable`, `answered`), rule fired, top-k chunk ids with distances and page labels, threshold used, model id/latency/token counts, verification result, and version stamps (app, prompt, rule list, index manifest id). Return `request_id` and route to the UI in a "debug details" expander. Stdlib logging is enough; no tracing library.
- **Privacy:** do not log raw question text by default, because staff may type patient details. Log a hash, length and matched rule name. Full text only behind an explicit local DEBUG flag, off by default and documented. Add a test that default logs contain no question text.
- **Eval harness** (design, zoom-out, comprehension, implementation-readiness, codebase-details, inventive-catalyst): a question file (JSON preferred to avoid a YAML dependency) with `id`, `question`, `category` (answerable, near_miss, unanswerable, refusal, emergency), `expected_status`, expected page(s) (a list or range; the book repeats facts), a short `must_contain` key phrase, and `valid_for_index`. One script prints a table: question, expected outcome, actual outcome, retrieval rank of the right chunk. [Deferred to section 6; v1 reports a pass/fail table per question, hit@5, and the false-answer rate on unanswerables.] Report separately: retrieval hit@1/3/5, answer accuracy, abstention accuracy, refusal/emergency precision and recall, and the false-answer rate on unanswerables (headline safety number, target 0). Split retrieval-only cases (no key needed) from LLM cases (pytest marker, excluded from the default run).
- Show which page range is currently indexed in the UI, so "I don't know" on a slice index is not read as "not in the book".
- Quote verification outcomes are counted (verified, repaired by normalization, rejected); a rising reject rate signals prompt or model drift.

### Cross-cutting findings

- **Blocker: no spec, and conflicting wording.** `CLAUDE.md` names `design_draft.md` as the source of truth; it does not exist. `CLAUDE.md` describes a general upload-PDFs app and says "sample/public docs only", while this project uses a copyrighted book (codebase-details, implementation-readiness). Write `design_draft.md` or revise `CLAUDE.md` before task 1: v1 scope, "upload means a local index step", gitignore entries, folder layout, data-flow statement, and the copyright reconciliation. `CLAUDE.md`'s "never store or log patient data" also needs the logging rule above.
- **Blocker: undefined numbers and formats** (implementation-readiness): chunk size and boundary rule, top-k, threshold and metric, API response shape, `normalize()` rule, test-set file format, pass thresholds. API shape if an API is kept: `POST /ask` returning `status` (`answered`, `no_answer`, `refused`, `emergency`, `unavailable`), `quote`, `framing` (one line max), `citation {doc_name, page_label, page_pdf}`, `message`, `request_id`; the citation always comes from chunk metadata.
- **Terms to define** (comprehension): "single fact" (one contiguous passage on one page that answers the question without combining passages, and what happens for multi-passage questions), and "near-miss" (one sentence plus an example; state which bucket near-miss items fall in).
- **Messages and disclaimer:** "not medical advice" and the emergency text are single constants, asserted in tests. Comprehension suggests showing the note on every answer, not just a footer. Every refusal or "I don't know" says what the user can do next.
- **Copyright and git:** the project is not a git repository yet. Create `.gitignore` first (`data/`, Chroma folder, extraction cache and dumps, logs, eval outputs, `.env`), add `.env.example` without a key, then `git init`. Eval files hold page numbers and short key phrases only, not book passages. Committed tests must not use the Merck PDF; mark any test that opens it with a marker and skip it when the file is missing.
- **Stack size** (zoom-out vs structural, disagreement): FastAPI plus Streamlit means two processes and an HTTP contract. Zoom-out would cut FastAPI: Streamlit imports `ask()` directly, and FastAPI is added when a second client appears (about 20 lines). Structural keeps a thin API (`POST /ask`, `GET /health`) with the pipeline callable directly. `CLAUDE.md` lists FastAPI, so dropping it changes the user's stated stack and needs their call. Either way `ask()` must be callable without a server so tests and the eval need none.
- **Suggested modules** (structural; [full tree deferred to section 6; v1 uses a flat layout of nine files, one per pipeline stage (updated 2026-11-22 from "about 6-8"; see `design_draft.md`), where only the files that touch pypdf, Chroma or Anthropic import those libraries]): `config`, `models`, `ingest/{extract,clean,chunk}`, `index/store` (the only importer of chromadb), `policy/{precheck,messages}`, `retrieve/retriever`, `answer/{generate,verify}` (generate is the only importer of anthropic), `pipeline` (the one orchestrator), optional `api`, `cli`, and `ui/`. Only three modules touch the outside world (pypdf, Chroma, Anthropic); everything else is pure and testable offline. Zoom-out would flatten this for a learner; choose the smaller layout that keeps the same three boundaries.
- **Tests without network or key** (codebase-details): pure functions (normalize, quote verification, rules, label formatting, chunker, page-range parsing, manifest compare, log redaction); Chroma with a small deterministic fake embedding function and a temp path so the ONNX model is not downloaded; fake Anthropic client behind a thin interface; a `live` marker skipped when the key is absent; [socket-blocking guard deferred to section 6] a hand-written conftest guard that blocks outbound sockets in unit tests (a socket-blocking library would need approval); pypdf tests using a tiny generated PDF or a mocked reader (writing real page labels may be fiddly).
- **Dependencies to confirm with the user** (CLAUDE.md: no libraries without asking): pypdf (decided), chromadb (heavy tree), anthropic, python-dotenv, pytest, ruff, httpx (UI client and FastAPI TestClient), uvicorn/fastapi/streamlit already in the stack, `python-multipart` only if uploads are built (not recommended), pyyaml only if the eval is YAML (use JSON). Pin versions.
- **Page-image display** (inventive-catalyst): rendering the page next to the quote would let a human verify extraction in one click, but needs a renderer pypdf does not provide. Deferred; ask before adding anything. A local "open PDF at page N" link is a no-library fallback.

---

## 3. Goals vs. Non-Goals

### Goals (v1)

- Answer single-fact questions over one book with one verbatim, citable passage or an explicit "I don't know".
- Make "verbatim" mean a checked substring of stored text under one documented normalization, ideally selected by id so it holds by construction.
- Show a correct, unambiguous page citation (label type shown, both numbers).
- Refuse patient-specific and symptom-to-diagnosis requests; route emergency-type questions to the emergency message; apply a single fixed precedence order with fixed messages.
- Never present text from model memory; any model output is selected or verified in code.
- Provide an eval scoring retrieval, answer, abstention and refusal/emergency separately on ~20 answerable (including near-miss) and ~10 unanswerable questions. [v1 (author, 2026-11-22): a pass/fail table per question, with counts per category (answerable, near-miss, unanswerable, refusal, emergency) at the bottom, plus hit@5; the fuller scoring is in section 6.]
- Make every answer explainable through a decision trace, without logging question text by default.
- Stay small enough for a learner: few modules, a visible rule file, a debug view.

### Non-Goals (v1)

- Upload UI, multi-document management, cross-document synthesis.
- Chat history, sessions, streaming, auth, caching, tracing frameworks.
- Table parsing, reranking, BM25 or other hybrid search (unless the eval shows failure and the user approves a library).
- LLM-based refusal classification.
- Any claim that the rule gate is a complete safety guarantee.
- Real patient data anywhere; committing the PDF, index, logs or book passages.
- Generated explanations beyond a fixed template or a mechanically checked one-line framing.

---

## 4. Alternatives Weighed

| Question | Option | Verdict from the lenses |
| --- | --- | --- |
| Who produces the quote | LLM writes quote and framing | Rejected: "verbatim" becomes a hope. |
| | Retrieval-only: chunk + citation + template | Recommended first baseline (Step A). |
| | LLM returns chunk or span id, code extracts the text | Recommended second step if it beats Step A; verbatim by construction. |
| | LLM returns quote text, code checks substring | Acceptable fallback design; needs the normalization rule. |
| | LLM as yes/no verifier only | Variant; adds a call but no free text. |
| Stored text | One cleaned form | Simpler, but quote is no longer source text. |
| | Raw plus normalized forms | Keeps quote tied to source; more mapping code. |
| Refusal | Keyword list on symptom words | Rejected: refuses valid lookups. |
| | Person-marker plus request-for-conclusion patterns with reason codes | Recommended. |
| | LLM classifier | Deferred: cost, non-determinism. |
| | Refuse versus redirect | Optional, only when the topic is easily extracted. |
| Retrieval boost | Plain embedding search plus threshold | Baseline. |
| | Heading path, outline/index narrowing, keyword check, lexical rerank | Add only if eval shows failures. |
| | BM25 / reranker | Needs a new library; ask first. |
| Slice | First ~200 pages | Rejected: mostly front matter. |
| | One contiguous chapter | Cheapest, least representative. |
| | Contiguous block plus distractor slices | Design's proposal. |
| | Spread-out ranges, or slice plus padding | Inventive-catalyst and codebase-details proposals. |
| Stack | FastAPI + Streamlit | In CLAUDE.md; structural keeps it thin. |
| | Streamlit calling `ask()` directly | Zoom-out's proposal; changes the stated stack. |
| Indexing | Upload endpoint | Rejected for v1. |
| | Admin CLI with page range, manifest-gated | Recommended. |
| Table and dosing text | Quote only | Weak for tables. |
| | Quote plus quality flag plus "check the page" | Recommended minimum. |
| | No dosing answer from flagged chunks | Codebase-details' safer default. |
| | Rendered page image | Needs a new library; deferred. |

---

## 5. Key Decisions & Staging for Next Steps

### Decisions needed from the user before building

1. **Spec first.** Write `design_draft.md` (or revise `CLAUDE.md`) to match this scope: one book, no upload, indexing as a CLI; reconcile "sample/public docs only" with the copyrighted book; state the data flow.
2. **Anthropic call: DECIDED (author, 2026-11-22).** Retrieval-only first (Step A). Step B (the model picks a chunk id or "none"; code prints the stored text) is a planned Milestone 2, not optional: the author's goal includes learning the Anthropic API (updated 2026-11-22; the first version of this decision said "only if it beats Step A"). It is still compared against Step A on the same questions, especially on how often it answers when it should say "I don't know". Book chunks would be sent to Anthropic in Step B, so the design draft must state that.
3. **FastAPI: DECIDED (author, 2026-11-22).** Keep a thin API (`POST /ask`, `GET /health`). `ask()` stays callable without a server so tests and the eval need none.
4. **Definition of "verbatim": DECIDED (author, 2026-11-22).** Verbatim means a contiguous piece of one stored chunk, after one documented, versioned cleanup step; the UI says "verbatim after whitespace and artifact cleanup". Store both raw and cleaned text per chunk; search and quote from the cleaned text; show the raw text behind an expander. Step A shows the whole chunk. If Step B is added, the model picks a chunk id and code prints the stored text.
5. **Framing line: DECIDED (author, 2026-11-22).** Fixed template, no generated framing in v1: "From <document>, p. <label> (PDF page <n>):".
6. **Dosing and table policy: DECIDED (author, 2026-11-22).** Flag table-like chunks at index time (signals: share of very short lines, digit density; thresholds in config) and show the quote with "Table text may be garbled. Check the book at page N." Any answer containing a dose also shows "Quoted from the book. Verify against current labeling." Revisit the stricter option (return only "see page N" for flagged chunks) if the extraction spike shows tables extract badly.
7. **Precedence and edge cases: DECIDED (author, 2026-11-22).** Fixed order: emergency, then patient-specific or diagnosis refusal, then retrieval (quote or "I don't know"). Emergency cues in first-person or current-patient phrasing get the emergency message and no book quote. Neutral reference phrasing ("treatment of anaphylaxis") is answered from the book. Emergency rules lean toward over-triggering; the gate is best-effort and the UI says so. Each rule has paired tests (reference-style and patient-style phrasing of the same topic).
8. **Slice choice: DECIDED (author, 2026-11-22).** About 200 pages as several spread-out ranges of about 40 pages each, not the first 200 pages and not one chapter. The slice must include ordinary prose, a table-heavy region, a dosing passage, an emergency-related section, and at least two overlapping topics so near-miss pairs exist. Ranges are chosen during the extraction spike, proposed to the author for approval, and recorded in config. The slice is a page-range setting on the same indexing command, not a separate code path.
9. **Pass thresholds: DECIDED (author, 2026-11-22), starting values.** 100% of displayed quotes are a piece of a stored chunk (by construction in Step A); 0 false answers on unanswerable questions (more false "I don't know" answers are accepted before any false answer); every refusal and emergency case gets the right reply; the correct page is in the top 5 for at least 70% of answerable questions. The 70% figure is open to revision after the first measurement. Report v1 results as a pass/fail table per question, with counts per category (answerable, near-miss, unanswerable, refusal, emergency) at the bottom, plus hit@5, not one percentage. The unanswerable set grows from about 10 to about 25 across emergency, diagnosis, patient-specific and out-of-book questions, with paired near-misses. If hit@5 is below 70%, the first fix to try (author, 2026-11-22) is prepending the section heading to each chunk, before any other change. Heading detection from plain pypdf text is heuristic, and the PDF outline is the safer source if present.
10. **Dependencies: DECIDED (author, 2026-11-22).** Approved now: pypdf, chromadb, pytest, ruff, httpx (plus fastapi, uvicorn and streamlit, already in the stack). Deferred to Step B: python-dotenv, anthropic. Not approved: python-multipart, pyyaml, BM25/reranker libraries, page-image rendering. Pin versions in a requirements file. Verify in the spike: chromadb's dependency tree and the first-run embedder download (about 80 MB, reported by a reviewer, unverified).
11. **Logging: DECIDED (author, 2026-11-22).** Question text is never logged by default. Each request gets a `request_id` and one structured log line (rule fired, top chunk ids with distances and page labels, cutoff used, outcome, stage timings, a hash and the length of the question). Full text only behind an explicit local DEBUG flag, off by default and documented. A test checks that default logs contain no question text. Test questions are referred to by id from the hand-written question file.

### Author decisions added 2026-11-22 (after the first decision pass)

- **Lean v1.** The manifest, integrity gate and config-mismatch refusal, the socket-blocking test guard, precision/recall reporting and the full module tree move to section 6. v1 names the collection and rebuilds when settings change, reports a pass/fail table per question plus hit@5, and uses a flat layout, originally "about 6-8 files" and now nine files (eight under `app/` plus `ui/app.py`), one per pipeline stage, where only the files that touch pypdf, Chroma or Anthropic import those libraries. The author chose this layout while drafting and kept the nine files on 2026-11-22 when the count was compared with the brief. The exact file list is in the design draft.
- **Step B is Milestone 2, not optional.** The model picks a chunk id or "none" and code prints the stored text. It is still compared against Step A on the same questions. Milestone 1 is Step A.
- **The author writes the test questions** from the slice pages. Claude supplies a template and the chosen page ranges, then waits.
- **If hit@5 is below 70%**, the first fix is prepending the section heading to each chunk.
- **Update CLAUDE.md to match this scope** is build step 1.

### Changes from the design review, Stage 5 (author, 2026-11-22)

The first design review (`zoom_out_report.md`) produced these changes. Where they differ from the decisions above, these win. The design document has the details.

- **Spike is a gate (finding 1).** Chunk rules, schema and the starting cutoff stay provisional until the spike has measured chunk token counts with the embedder's tokenizer (and the other spike items listed in the design).
- **Page-edge cue (finding 2).** A chunk that probably continues across a page break shows "may continue on the next page / from the previous page". No neighbouring chunk is shown in v1.
- **Table and dose (finding 3).** Changes decision 6: a table-flagged chunk that also contains a dose shows "see page N" with the raw page text in an expander and no inline quote. Other table-flagged chunks are quoted with the table warning.
- **Cutoff calibration (finding 4, partly accepted).** The cutoff is calibrated with an extra set of obviously off-book questions, which may be generated. A second check goes to section 6, triggered by any false answer in the eval.
- **Eval counts (finding 5, partly accepted).** The eval adds false-refusal and false-emergency counts. No extra banner. A model "specific person" flag goes to section 6.
- **Pass criteria (finding 6).** Changes decision 9: a top-1 pass rate (placeholder 70%) is the quality threshold. hit@5 is a diagnostic only. One denominator is used everywhere (answerable and near-miss questions valid for the index). Five blind questions are added. The "first fix" of adding the section heading to each chunk is now triggered by the top-1 pass rate being below its threshold, not by hit@5.
- **Settings hash (finding 7).** The collection name includes a short hash of the settings that decide what is stored. A mismatch gives `unavailable` with "rebuild the index". This replaces the README-only rebuild rule.
- **Plan detail (finding 8).** Function signatures and per-function tests move to task notes written at each build step.
- **Milestone 2 stub (finding 9).** Milestone 2 is reduced to its goal, the ID-only rule and the data-egress note. The failure fallback decision is deferred to Milestone 2.
- **Logging (finding 10).** Changes decision 11: per-stage timings and the question hash are dropped; the question length stays. Log writes are best effort. No question text by default. The response models stay in `ask.py`.
- **Raw text (finding 11).** Changes decision 4's storage: raw text is kept once, in the extraction cache, as whole-page text, and is shown in a "Show raw page text" expander. Chroma holds the cleaned chunk text only.
- **Standalone design (finding 12).** The design restates the decisions it rests on, uses neutral wording, and keeps eight alternatives in full with the rest folded into one line each.

### Suggested build order (revised 2026-11-22; the earlier order was merged from all lenses)

Each step is one task with its own tests, then stop and explain.

**Milestone 1: Step A, retrieval-only.**

1. Update CLAUDE.md to match this scope: one book, indexing through a CLI command (no upload), local use only (copyright), and the logging rule. Five edits were already applied on 2026-11-22 (scope, local-only note, logging rule, retrieval-only wording, approved libraries). The three follow-up fixes were also made on 2026-11-22: the Milestone 2 wording replaced "only if it beats the baseline", the Structure line now says data/ holds the Merck PDF (gitignored), and the file was trimmed to 49 lines. What remains for this step is a final check against `design_draft.md` once it exists.
2. Repo setup: `.gitignore`, `.env.example`, `git init`, `design_draft.md`, config module (paths, thresholds, page range, message constants), flat layout.
3. Extraction spike on about 10 pages, then the slice: pypdf text plus page labels, written to a gitignored JSONL; read by eye; build the citation label function with tests. Confirm the pypdf and Chroma API assumptions here. Propose the slice page ranges for approval.
4. `clean`/`normalize` functions and the extraction-quality flag, with tests.
5. Chunker (page-bounded, with metadata) and Chroma indexing with deterministic ids and a named collection that is rebuilt when settings change (tested with a fake embedder).
6. **Question handoff (author's step).** Claude gives the author a question-file template (id, question, category, expected outcome, expected page(s), short key phrase, valid-for-index) and the chosen slice page ranges, then stops and waits. The author writes the test questions from the slice pages. Claude does not write them.
7. Eval script: a pass/fail table per question plus hit@5, run on the author's questions.
8. Retrieval function and a script printing top-k distances. Measure hit@5 on the answerable questions before any LLM exists; this is the cheapest check on the whole concept. If the top-1 pass rate is below its threshold (changed from hit@5 on 2026-11-22), first try prepending the section heading to each chunk. The spike in step 3 is a gate for the chunk rules.
9. Rule-based pre-check with paired reference/patient tests, false-positive list, and message constants.
10. The threshold-only answer path (whole chunk shown with the fixed framing template) with the decision-trace log.
11. API and Streamlit UI with the "not medical advice" note, indexed-range display and debug view.
12. Threshold tuning on the question set; then full-book index, same questions, re-tune.

**Milestone 2: Step B, Anthropic picks a chunk id.**

13. Ask before adding `anthropic` and `python-dotenv`. Add one structured call: the top 3-5 chunks go in, the model returns a chunk id or "none", and code prints the stored text. Temperature 0, low `max_tokens`, model id pinned in config. State the data flow (book text leaves the machine) in the design draft. Run the same questions and compare against Step A, especially false answers on unanswerable questions.

### Open risks to carry forward

- The rule gate will have false positives and false negatives; the brief and UI must say it is best-effort.
- Thresholds tuned on the slice will shift on the full book.
- Embedder behaviour, first-run download, distance defaults and pypdf label API are unverified until the spike.
- Extraction quality on tables and dosing is unmeasured until the spike.
- The Merck Manual is copyrighted; verbatim quoting in the UI, any logs or eval outputs, and (in Step B) text sent to the Anthropic API need an explicit local-only stance.

---

## 6. Later (after v1 works)

Moved here on 2026-11-22 at the author's request, to keep v1 lean for a learner. Nothing is deleted. The original review wording is kept below, and the matching places in section 2 carry a pointer to this section.

### 6.1 Index manifest, integrity gate, config-mismatch refusal

*v1 instead:* name the collection and rebuild it when settings change.

Original wording (section 2 (e), "Manifest and integrity gate"): record file sha256, page count, chunk count, pages with empty or very short text, pypdf/chromadb/embedder versions, normalization version, chunk parameters, metric, threshold, page range, and an `indexed_complete` flag set only at the end. The query path refuses to run with a clear message if `indexed_complete` is false or the hash does not match the PDF. Expose it via status endpoint or UI.

Original wording (section 2 (e), "Index versioning", the refusal sentence): Refuse to query an index whose config differs from the current one.

Related reviewer points: store the embedder name, chunk settings, normalization version and PDF hash in the collection metadata; build a new collection and switch a config pointer when swapping the embedder; keep the old collection until the new one passes the question set; serve queries only from a collection marked complete.

### 6.2 Socket-blocking test guard

*v1 instead:* unit tests use pure functions, a fake embedder and a fake client, with no guard against outbound network calls.

Original wording (section 2, "Tests without network or key"): a hand-written conftest guard that blocks outbound sockets in unit tests (a socket-blocking library would need approval).

### 6.3 Precision/recall and fuller eval reporting

*v1 instead:* a pass/fail table per question plus hit@5, and the false-answer rate on unanswerables.

Original wording (section 2 (g), eval harness): report separately retrieval hit@1/3/5, answer accuracy, abstention accuracy, refusal/emergency precision and recall, and the false-answer rate on unanswerables (headline safety number, target 0).

Original wording (section 2 (c), testing): report refusal precision and recall.

### 6.4 Full module tree

*v1 instead:* a flat layout of nine files (updated 2026-11-22 from "about 6-8"), one per pipeline stage, where only the files that touch pypdf, Chroma or Anthropic depend on those libraries and everything else is plain code testable offline.

Original wording (section 2, "Suggested modules", structural reviewer): `config`, `models`, `ingest/{extract,clean,chunk}`, `index/store` (the only importer of chromadb), `policy/{precheck,messages}`, `retrieve/retriever`, `answer/{generate,verify}` (generate is the only importer of anthropic), `pipeline` (the one orchestrator), optional `api`, `cli`, and `ui/`. Only three modules touch the outside world (pypdf, Chroma, Anthropic); everything else is pure and testable offline. Zoom-out would flatten this for a learner; choose the smaller layout that keeps the same three boundaries.

### 6.5 Items the earlier brief already left for later

Not changed by this update; listed so they are in one place: LLM-based refusal classification, table parsing, reranking and BM25 or other hybrid search (need a new library and approval), rendered page images, the stricter "see page N only" dosing option for every table-like chunk (revisit if the spike shows tables extract badly; v1 uses it only for table-like chunks that contain a dose), and an upload UI.

### 6.6 Deferred by the Stage 5 design review (2026-11-22)

Recorded at the author's request. The design's Future Improvements section lists the same items.

- **A second check on the "I don't know" cutoff.** A gate that does not rely on embedding distance, such as a rare content word from the question appearing in the chunk, or a margin between the first and second result. Trigger: any false answer on an unanswerable question in the eval. Reviewer caveat: a word check can reject legitimate paraphrases ("blood thinner" versus "anticoagulant"), and a margin rule behaves oddly when the book repeats facts.
- **A model flag for "this question is about a specific person"** in Milestone 2. It could only add caution, never suppress a rule result, and must fail closed if the call fails.
- **Milestone 2 failure handling.** Whether a failed model call returns `unavailable` or falls back to the Step A answer, labelled as retrieval only. The two paths could give different answers to the same question, which complicates the trace and the eval. Decided when Milestone 2 is designed.
- **Showing the neighbouring page's chunk**, separately cited, when a quote continues across a page break.
- **A broad person-marker banner** for questions that pass the rules, answered with "this passage is general reference only". Not adopted: it would fire on many legitimate lookups and teach users to ignore it.
- **A models module** separate from `ask.py`, if `ask.py` grows (the response models stay in `ask.py` for now).
- **Richer logging:** per-stage timings and a question hash, if a real need appears.
