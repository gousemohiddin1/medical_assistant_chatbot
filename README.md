# Clinic Reference Assistant

A learning project: a chat-with-docs assistant for a fictional clinic's staff. It indexes one
medical reference PDF (the Merck Manual, 19th edition, kept in `data/`) and answers a question
with a verbatim quote and its page. Local use only. Not for real patient use and not medical
advice. The PDF and the search index are git-ignored and never committed.

**Status:** a learning prototype, not a production system. On the current 52-question full-book
evaluation, top-1 was 40/52 with local selection and 47/52 with the OpenRouter selector; see
[Limitations and what did not work](#limitations-and-what-did-not-work).

Design: `docs/designs/clinic_reference_assistant.md`. Spike results:
`docs/designs/spike_decisions.md`. Project rules: `CLAUDE.md`. Current state and how to resume:
`STATUS.md`.

## What it does

You type a question. The app finds the closest passages in the book, picks one, and shows that
passage exactly as stored, with the document name and the page ("eBook p. 1250 (PDF 1260)").
It never writes text of its own and never answers from memory. Every question ends in one of
four results:

| Result | When | What you see |
| --- | --- | --- |
| Answer | A passage passes the "I don't know" test | The quote, its citation, and notes (a dose warning, a missing table, a passage that may continue on the next page) |
| I don't know | Nothing in the book supports an answer | A fixed message, no quote |
| Refusal | A diagnosis or a question about a specific patient ("my patient has a rash, what is it?") | A fixed message that says how to rephrase, no search |
| Emergency | A first-person crisis or an urgent situation ("he is not breathing") | "Contact a clinician or emergency services", no quote |

Dosing appears only as quoted from the book, with its page. A "Why this result" panel shows the
rule that fired, the top passages, their scores and the cutoff.

## Setup

Needs Python 3.13. All commands run from the repository root.

```bash
python3.13 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
```

Then:

1. Put the PDF at `data/medical_diagnosis_manual.pdf` (it is not included).
2. Download the local re-ranker model once (about 91 MB, checked against a SHA-256):
   `python -m app.rerank --download`. Without it the app still works, using distance only.
3. Build the index: `python -m app.index`. The first run also downloads an 80 MB embedding model.
   The default `slice` scope (188 pages) takes about 20 seconds. For the whole book run
   `CLINIC_SCOPE=full python -m app.index` (about 5 minutes). Each scope has its own index.
4. Start the API, then the UI (see Commands), and open http://localhost:8501.

Until the index exists every question answers "unavailable". After you rebuild an index,
restart the API: it reads the index once at startup.

## Settings

Settings are read from the environment. The app and the eval also load a `.env` file in the
repository root (copy `.env.example`; it is git-ignored). A variable already set in the shell wins
over the file. Never commit a real key.

| Variable | Default | Meaning |
| --- | --- | --- |
| `CLINIC_SCOPE` | `slice` | `slice` (five page ranges, 188 pages) or `full` (the whole book) |
| `CLINIC_SELECTOR` | `local` | `llm` makes a model (via OpenRouter) pick the best of the 5 passages and sends the question and those passages out (the UI shows a notice); needs `OPENROUTER_API_KEY`. Measured on the full book: top-1 38 to 43 of 51 |
| `CLINIC_QUERY_REWRITE` | `0` | `1` asks the configured OpenRouter model for one alternate wording of the question before hybrid search; only the question is sent for this extra request, and patient-detail questions are withheld. Experimental; needs `OPENROUTER_API_KEY`. |
| `CLINIC_READER` | `local` | `openrouter` turns on the online reader: the question is sent to OpenRouter (default model `google/gemini-3.1-flash-lite`, change with `CLINIC_READER_MODEL`) to plan the search, then again with up to 12 passages from the book so a model can write the answer; the passages it used are shown under it, exactly as stored. Any failure, a question that looks like it holds a person's details, or an answer with a number its passages lack falls back to the stored quote. Needs `OPENROUTER_API_KEY` and account credit; the request asks for providers that do not keep or train on prompts. The UI shows a notice. Measured on 140 unseen questions plus the repo's own question sets: see STATUS.md |
| `CLINIC_MODEL` | `anthropic/claude-haiku-5.5` | The OpenRouter model id for the selector |
| `CLINIC_TOOL_CHOICE` | `force` | `auto` for models that reject a forced tool call (Sonnet 5.5) |
| `CLINIC_RERANK` | on | `0` turns the local re-ranker off (distance only) |
| `CLINIC_DEBUG` | off | `1` adds the question text to the log |
| `CLINIC_API_URL` | `http://127.0.0.1:8001` | Where the UI finds the API |
| `OPENROUTER_API_KEY` | none | For the online reader, the selector, the query rewrite and `--compare`; keep it in `.env` |

The other settings (chunk sizes, excluded pages, slice ranges, cutoffs) live in `app/config.py`.

## Commands

| Task | Command |
| --- | --- |
| Run the API | `uvicorn app.main:app --host 127.0.0.1 --port 8001` |
| Run the UI | `streamlit run ui/streamlit_app.py` |
| Test | `pytest` (`pytest -m realpdf` also opens the real PDF) |
| Lint | `ruff check . --fix && ruff format .` |
| Build the index | `python -m app.index` |
| Evaluate | `python -m app.eval [--calibrate] [--no-rerank]` |
| Compare Step A with the model (sends text to OpenRouter) | `python -m app.eval --compare [--model ID ...] [--tool-choice auto]` |
| Download the re-ranker model (once, ~91 MB) | `python -m app.rerank --download` |
| Summarize the request log | `python -m app.logs [--eval] [--file PATH]` |

Start the API first, then the UI. The API uses port 8001 because port 8000 is often taken by
other projects. If 8001 is also in use, start the API on another port and tell the UI where it is
(in `.env` or the shell):

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8002
export CLINIC_API_URL=http://127.0.0.1:8002
streamlit run ui/streamlit_app.py
```

## How an answer is chosen

1. **Rules first.** Emergency and refusal rules (`app/policy.py`) run before any search.
2. **Search.** With the local reranker available, vector and BM25 results are fused from the
  original and any alternate question wordings (`app/keyword.py`); otherwise the app uses the
  closest passages by cosine distance (`app/search.py`, Chroma). Each passage is embedded
  together with a label, "chapter > disease > section" (`app/context.py`); the label is never
  shown and never part of the quote.
3. **Re-rank.** A small local model scores each passage (with its label) against the question. The best score
   picks the passage, and a score of at least 1.75 is needed to answer (`app/rerank.py`). If the
   model is missing the app uses the distance cutoff (0.38) instead.
4. **Optional model selector.** With `CLINIC_SELECTOR=llm` a model picks one of the five by id
   or says none (`app/select.py`). It never writes the quote.
5. **Alternates.** When an answer is given, the next two passages in the ranking are shown under
   it as "Also found", each a stored quote with its own citation and notes (`alternates` in
   `app/config.py`; 0 turns them off). They never change the answer or the "I don't know" gate.

With `CLINIC_QUERY_REWRITE=1`, an additional question-only request generates one alternate
wording. Hybrid vector and BM25 search run for the original, abbreviation-expanded, and rewritten
wordings, then fuse their candidates. A rewrite error falls back to the existing search; personal
detail questions are not sent for rewriting. The setting is off by default and adds latency and
provider calls, so compare it on the evaluation set before enabling it for routine use.

On 2026-11-30, this experiment produced 46/52 top-1 with the OpenRouter selector, versus 47/52
without rewriting. Strict passage recall@5 increased from 50/52 to 51/52, with zero false answers
in both runs. Because top-1 regressed and the improvement was only one passage, rewriting remains
opt-in and is not the adopted retrieval fix.

## Privacy

- By default nothing leaves the machine.
- Logs go to `data/logs/` (`ask.jsonl`, and `eval.jsonl` for evaluation runs). They hold the
  status, the rule, the passage ids, scores, the time each stage took and the question length,
  never the question text unless `CLINIC_DEBUG=1`.
- Do not type real patient details. The selector is off by default. When on, the question and
  the top 5 passages go to OpenRouter and on to Anthropic. A question that looks like it holds a
  person's details (my, his, her, an age, a name, an email, a long number) is not sent: the local
  answer is used and the "Why" panel says so. Retention policies of OpenRouter and Anthropic were
  not checked.
- With `CLINIC_QUERY_REWRITE=1`, eligible questions are also sent alone to OpenRouter for an
  alternate search wording. Patient-detail questions are withheld by the same heuristic; this is
  not a guarantee that all identifying information will be detected.
- With `CLINIC_QUERY_REWRITE=1`, the question is also sent alone to OpenRouter for an alternate
  search wording. Patient-detail questions are withheld by the same heuristic; this is not a
  guarantee that all identifying information will be detected.

## Observability

Every request writes one JSON line (see Privacy) and returns the same detail in its `trace`.
The "Why this result" panel shows it: the rule, the gate, the top passages with scores, the
cutoff, the model's pick or fallback, query-rewrite status, and the time taken (total, search,
rewrite, re-rank, model).
`search` includes embedding the question. `python -m app.logs` summarizes a log file: how many
questions ended in each status, which rules fired, which gate and selector were used, the median,
95th-percentile and longest time per stage, and model tokens. `GET /health` shows whether the
index, the re-ranker, the selector and query rewriting are ready. There are no dashboards or alerts, and the log
files are not rotated.

## How it was built: the Elephant-Goldfish Model

The project was planned and reviewed with the Elephant-Goldfish Model (EGM), an open-source
plugin published by Google at [github.com/google/elephant-goldfish-model](https://github.com/google/elephant-goldfish-model),
used here inside Claude Code. EGM is not part of this repository and its licence is its own
(see its repository). This project only used it, and is not affiliated with or endorsed by
Google. The idea: the **Elephant** is the main session that holds the whole conversation
and the author's decisions. A **Goldfish** is a reviewer sub-agent that starts in a fresh
context with no conversation history, so it reads a document the way a new teammate would and
cannot be talked round by earlier discussion. The author made every design decision; the
Goldfish reviewers only found problems.

| Step | What happened | Artifact in this repo |
| --- | --- | --- |
| Brainstorm | Multi-turn questions, then parallel Goldfish reviews through different lenses (design, codebase details, zoom-out, comprehension, implementation readiness, structure, inventive catalyst). 11 decisions settled. | `concepts_brief.md` |
| Draft | The design written section by section, each approved by the author before the next. | `docs/designs/clinic_reference_assistant.md` |
| Review, stages 5 to 9 | Zoom-out, comprehension test, critic review, intermediate zoom-out, implementation readiness. The author decided what to accept. | `zoom_out_report.md`, `comprehension_report.md`, `critic_report.md`, `intermediate_zoom_out_report.md`, `implementation_readiness_report.md` |
| Phase 1: the spike | Measurements on the real PDF before any app code: page labels, text cleanup, chunking, embeddings, timing. It ended in a pass-or-fail gate that the author set to pass. | `docs/designs/spike_decisions.md`, `spike/` |
| Phase 2: build | Twelve tasks, one at a time: explain, build, test, stop, commit on request. | `STATUS.md` (the log) |
| After the build | A fresh-context code review of the finished code, then fixes. | `STATUS.md` |

What the reviews changed: the zoom-out and readiness reviews pointed out that the plan depended
on facts about the PDF nobody had measured, and that the spike had no effect on the tasks after
it. The plan was split into a measuring spike with a pass-or-fail gate, and a build phase. The
spike then found that tables and figures are only placeholders in this PDF and that paragraph
detection was unreliable, which changed the chunking and the risky-text warnings. Those
decisions are recorded in the design doc and `spike_decisions.md`.

## Project layout

| Path | What it is |
| --- | --- |
| `app/extract.py` | Reads the PDF (the only file that imports pypdf); cleanup; dose and page-edge detectors |
| `app/index.py` | Sentence chunking, placeholders, writing the index and the raw-page cache |
| `app/search.py` | Opens the index and finds the closest passages |
| `app/rerank.py` | The local re-ranker model and its download command |
| `app/select.py` | The optional OpenRouter model selector |
| `app/policy.py` | The emergency and refusal rules and every fixed message |
| `app/ask.py` | `ask()`: the order of checks, the response, the trace and the log line |
| `app/main.py` | The FastAPI app: `POST /ask`, `GET /health` |
| `app/eval.py` | The evaluation and the calibration and comparison reports |
| `app/logs.py` | The request-log summary: status counts, rules, gates, latency, tokens |
| `app/config.py` | All settings |
| `ui/streamlit_app.py` | The page; it talks to the API and never imports `app` |
| `ui/orca_style.py` | The look of the page (colours, gradient, cards, starter prompts), taken from the Orca web UI in `rag-for-unstructured-data-altgan2`; plain strings, escaped, no `app` import |
| `.streamlit/config.toml` | The light and dark colour themes (Orca's palette); the page follows the system setting |
| `tests/` | The tests, and the question files for the evaluation |
| `spike/` | Throwaway measurement scripts from Phase 1 (exempt from tests) |
| `docs/designs/` | The design and the spike decisions |

## Evaluation

`python -m app.eval` asks every question in `tests/questions.json` and reports, for each scope:
the top-1 pass rate (the shown quote is on an expected page and contains the key phrase), hit@5,
false answers (an unanswerable question that got an answer), refusals and emergencies handled by
their rule, whether each quote equals the stored passage, and the blind questions on their own
line. Exit codes: 0 fine, 1 an unanswerable question was answered, 2 the run could not start
(missing question file, key or index). `tests/offbook_questions.json` holds unrelated questions
for setting the cutoff, and `tests/questions_guide.md` explains how to write new questions.

### Question sets

Every set is a JSON array in `tests/`, in the format described in `tests/questions_guide.md`.
Run one with `python -m app.eval --questions tests/<file>` (add `--reader` for the online reader,
and `CLINIC_SCOPE=full` for the full book). A question counts as right ("strict") when the answer
cites a page in `expected_pages` and the cited passage holds the `must_contain` phrase.

| File | Questions | What it is for |
| --- | --- | --- |
| `questions.json` | 91 on the full book: 52 answer-type (42 answerable, 10 near-miss), 28 unanswerable, 6 refusal, 5 emergency; 5 are blind | The author's main set. Cutoffs, ranking and the safety rules were tuned on it, so its numbers are the most optimistic. The 5 blind questions were written from chapter headings only. Works on both the slice and the full book. |
| `holdout.json` | 20: 8 answerable, 2 near-miss, 10 unanswerable | Author's questions kept out of `questions.json` so the tuning numbers stay comparable. Run once, nothing tuned after. |
| `everyday.json` | 30: 25 answerable, 5 unanswerable | Questions in the plain everyday wording a staff member would type, not the book's wording. Run once, nothing tuned after. 23 of the 30 need the full book. |
| `broad_unseen.json` | 140: 92 answerable, 48 unanswerable | A wide, mixed set written with Claude's help after the retrieval was tuned, so it was unseen by that tuning; every expected page was checked against the book text. Used to compare the local answer with the online reader. The Eylea guard was added after seeing it. The answerable questions need the full book. |
| `brand_names.json` | 40: 10 answerable, 30 unanswerable | The brand-name test. 25 new drugs whose brand and generic name are not in the book, plus 5 other new topics (long COVID, TAVR, a 2022 guideline, an ICD-10 code, off-topic), must all give "I don't know". 10 answerable questions use a brand the book never prints but whose generic name it does (for example Zyvox and linezolid). Written after the last code change, so a clean check. The answerable questions need the full book. |
| `mostly_unanswerable.json` | 60: 24 answerable, 36 unanswerable | A stress test of "I don't know". Unanswerable: 12 new-drug brands, new diseases and technology (vaping injury, MIS-C, smartwatch, ChatGPT), 3 current guidelines, 3 admin questions, 10 off-topic (including dog and horse doses); every key term was checked absent from the whole book. Answerable: plain, everyday, dose, multi-part and abbreviation questions, each phrase checked on its page. The answerable questions need the full book. |
| `offbook_questions.json` | 20 unrelated questions | Not graded. Used only to see how high the answer scores of unrelated questions go, to set the answer cutoff. |
| `questions.template.json` | 5 unfilled rows | A blank template. The loader rejects it on purpose, so it cannot be evaluated by mistake. |

Limits: a set of this size shows differences of a few questions as noise; some "misses" are gaps in
the expected-pages list and not real errors; the three newest sets were not run on the slice
scope.

## Results (2026-11-26, the first measurement; later results are below)

Top-1 pass rate on the author's 25 (slice) and 31 (full book) answerable questions. Every
column had 0 false answers on the unanswerable questions, and every quote is the stored chunk.

| How the answer is chosen | Slice | Full book |
| --- | --- | --- |
| Cosine distance only (Step A) | 12 of 25 | 16 of 31 |
| **Plus the local re-ranker (default)** | **16 of 25 (64%)** | **20 of 31 (65%)** |
| Haiku 5.5 picks the chunk (opt-in, OpenRouter) | 19 of 25 | 20 of 31 |
| Sonnet 5.5 picks the chunk (opt-in, OpenRouter) | 20 of 25 | 21 of 31 |

The design's 70% top-1 target is not met; the author accepted that. The model selector sends
the question and the top 5 chunks to OpenRouter, so it is off by default. It did not clearly
beat the local re-ranker, which is why the re-ranker stays the default. The question set is
small, so differences of one question are within noise.

## Results now (2026-12-10)

Full-book index (`CLINIC_SCOPE=full`), strict top-1 (the shown passage is on an expected page and
holds the key phrase), after hybrid search, abbreviation expansion and the context label. 0 false
answers on every set run after the last code change.

| Question set (answerable) | Default (local quote) | With the online reader |
| --- | --- | --- |
| `tests/questions.json` (52) | 40 | **45** (right passage shown: 49) |
| `tests/holdout.json` (10) | 8 | **9** (shown 10) |
| `tests/everyday.json` (25) | 9 | **15** (shown 20) |
| `tests/broad_unseen.json` (92) | 44 | **62** (shown 79; local 52) |
| `tests/mostly_unanswerable.json` (24) | 11 | **21** (shown 23; local 13) |

Unanswerable questions: the reader refused 30 of 30 in `tests/brand_names.json` (the local
answer gave one false answer there) and 35 of 36 in `tests/mostly_unanswerable.json` (the one
miss was refused by the policy rule, as in the local answer). Read these with care:

- The reader numbers need `CLINIC_READER=openrouter`, an OpenRouter key with credit and the full
  index. They were measured with `google/gemini-3.1-flash-lite`; every guard (number check,
  "the passages do not cover it" check, rare-word check) is a phrase or word rule, not a proof.
- The Eylea rule was added after seeing the `broad_unseen` set, so `brand_names.json`
  (answerable part: 9 of 10 with the reader, 0 of 10 locally) and `mostly_unanswerable.json` are
  the cleaner evidence. Some "misses" are ground-truth gaps (a correct answer on a page missing
  from the expected list); the strict score was kept. Re-run any file with
  `CLINIC_SCOPE=full python -m app.eval --reader --pause 1 --questions tests/<file>`.
- Known wrong-page cases: blind-02 and the folate/methotrexate question. The default stays the
  local quote; `provider.data_collection: deny` asks OpenRouter not to keep prompts but does not
  guarantee it, so arrange paid or zero-retention terms before any real patient data.

## Limitations and what did not work

This is a learning project and a prototype. Please read this before relying on any number above.

**Accuracy**
- **About one answerable question in three gets the wrong passage.** Top-1 is 64% (slice) and
  65% (full book), against a 70% target that was not met. hit@5 (the right page is among the
  top 5) is 88% and 81%, so some misses are retrieval misses that no re-ranker can fix.
- **Typical failures:** the right page but the key fact sits in a neighbouring chunk; a
  near-miss question gets the passage of the similar topic; a blind question whose right page
  was not in the top 5 at all.
- **The model selector did not clearly help.** Haiku gave 19 and 20, Sonnet 20 and 21, against 16
  and 20 for the local re-ranker. One question is a 3 to 4 point swing, so the full-book
  difference is within noise. Haiku also did worse on one blind question (3 of 5 on the slice,
  against 4 of 5 for the re-ranker), and Sonnet's calls failed 2 times in about 39 on each
  scope (it needs a looser tool-call setting). A model call also sends text to a third party.

**How little was measured**
- **Small test set.** 25 (slice) and 31 (full book) answerable questions, 14 and 8 unanswerable
  ones, and only 5 blind ones. The author wrote them, and all but the 5 blind ones were used while tuning.
- **"0 false answers" is a claim about these questions only.** The 1.75 score cutoff sits in a
  gap measured on just those unanswerable questions, so a new unanswerable question could
  still get an answer.
- **The judge is simple:** the cited page is expected and a key phrase is in the quote. It
  does not check that the passage fully answers the question.
- **No clinician has reviewed anything,** and no real clinic workflow was tested.

**Limits of the source and the extraction**
- **Tables and figures are not in the PDF,** only one-line placeholders (872 tables and 213
  figures). Anything that lives in a table cannot be quoted, and the app says so.
- **Chunks never cross a page.** An estimated 18% of chunks that contain a dose are cut at a page
  edge (the limit was 2%), and about 5% have the dose itself split. The app shows a "may continue" note and a snippet of the next page, which is a workaround
  and not a fix.
- **Extraction artefacts remain:** superscripts and subscripts come out with a space ("H 1
  blockers"), and paragraph detection was tried and dropped as unreliable, so chunks are
  sentence-based.
- **Known, skipped issue:** the sentence splitter does not cut after a number followed by a
  period, which merges some sentences and leaves 3 chunks over the 800-character limit.
- **Only English, and only this one book.**

**Safety rules**
- **The refusal and emergency rules are hand-written patterns,** not a clinical triage system.
  A review found phrasings they missed (some suicidal and current-patient phrasings), which
  were then fixed, so others may remain. They also over-trigger on purpose in places, for
  example "How is a patient having chest pain evaluated?" gets the emergency reply.
- **The app is not medical advice** and must not be used for real patient decisions.

**Operations**
- **No authentication, rate limits, dashboards or alerts,** and log files are not rotated. It
  is a single-user tool that listens on localhost only.
- **The evaluation is run by hand,** not by a build that fails on a regression.
- **Not verified:** OpenRouter's and Anthropic's data-retention policies, and the licence of
  the re-ranker model (believed Apache-2.0).
- **One mistake along the way:** a test once read the real `.env` and made live model calls. It
  cost cents and was fixed, and tests no longer read `.env`.

### Context label on every chunk (2026-11-29), the change that helped

Many answer chunks never name their disease. Each chunk now gets a "chapter > disease > section"
label from the page footer and the headings, used for the search and the re-ranker only. Slice and
full book, same questions: top-1 **18 of 25 (72%) and 21 of 31 (68%)**, up from 16 and 20; hit@5
24 of 25 and 29 of 31, up from 22 and 25; 0 false answers; quotes unchanged. The slice meets the
70% target and the full book does not. **Blind questions fell from 4 of 5 to 3 of 5** on both
scopes, and the gain on the full book is one question, so treat it as a real but modest gain. The
first build of the label step did worse than the trial (17 and 20) because missed headings carried
the wrong disease forward; fixing the heading rules (bullet-led headings, Title Case, a new
chapter clears the disease) is what produced these numbers.

### Showing alternates (2026-11-29)

The right passage is usually in the ranking but not first. With the best answer plus two
alternates the right passage is shown for **20 of 25 (80%) on the slice and 24 of 31 (77%) on the
full book**, with top-1 unchanged (16 and 20), 0 false answers and every quote equal to the
stored chunk. The eval prints this as "right passage shown, best answer or alternates".

### What was tried after the first results (2026-11-29), slice, none adopted

All used the same questions and the adoption rule (0 false answers, top-1 not worse, a gain of
several questions). Top-1 of 25 on the slice; today's pipeline is 16.

| Change | Result |
| --- | --- |
| Re-rank a pool of 10, 15 or 30 instead of 5 | 16 of 25; one false answer from pool 10 up. Full book 21 of 31 (+1). |
| `bge-reranker-base` (int8) instead of the current re-ranker | 12, 10 and 9 of 25 at pools 5, 10, 20; slower; no usable gate |
| Smaller chunks (max 400, 300, 250 characters) | 11, 12 and 12 of 25 |
| Parent-child (small children found, 800 or 1600-character parents re-ranked) | 12 to 15 of 25 |
| LangChain `RecursiveCharacterTextSplitter` 1000/200, as in the course notebook | 15 of 25; 69 to 88% of its chunks start mid-sentence |
| **Vector + BM25 keyword search merged by reciprocal rank fusion** (top 5 of the merge re-ranked; trial only) | slice 18 of 25 (same); full book **24 of 31 (from 21)**; 0 false answers; not built in yet |
| `bge-small-en-v1.5` embedder instead of MiniLM (with the context label) | slice 17 of 25 and one false answer; full book 20 to 22 of 31 against 20 to 21. Within noise, not adopted |

A by-eye look at the failures found chunks that straddle two sections (18% of chunks have a
heading in the middle) and an answer chunk that does not name its disease. The label change that did help is described above. Untested ideas: a stronger embedder, keyword search.

## Retrieval plan (status 2026-12-13)

This plan was written on 2026-11-29. Since then: more questions were written (hold-out, everyday,
`broad_unseen`, `brand_names` and `mostly_unanswerable`); hybrid keyword search is built and on; abbreviation expansion is
built; the pool of 10 for the local re-ranker was tried and not adopted (top-1 39 against 40 of
52; the online reader uses a pool of 12); the bge-small embedder was tried and not adopted;
query rewriting is built but opt-in (46 against 47 of 52); the online reader is built (see
Settings). Overlapping chunks were not tried. The original plan follows, unchanged.

The biggest remaining weakness is retrieval. The search keeps only the 5 closest passages, and
the re-ranker or model can only choose among those 5. If the right passage is not in the 5,
nothing after the search can recover it. The right page is in the top 5 for 88% (slice) and 81%
(full book) of the questions, so that is the ceiling today, against 64-65% reached. Earlier
measurements found the right passage in the top 10 for 25 of 25 (slice) and 29 of 31 (full book),
so a wider net recovers most of the misses.

The approach, in the order to try it. Each step is measured with the same evaluation, and kept
only if there are still 0 false answers, top-1 is not worse on either scope, and it gains several
questions (one question is within noise on this small set):

1. **Write about 20 more questions first,** mostly unanswerable and near-miss ones, so a gain
   can be told from noise and the 1.75 cutoff rests on more than 14 and 8 unanswerable questions.
2. **Widen the candidate pool from 5 to 10** and let the re-ranker and the model pick from it.
   No new library. This changes the earlier rule "send only the top 5 chunks to the model", so
   it needs the author's approval.
3. **A better local embedding model** (run with the same `onnxruntime` stack as the re-ranker),
   which finds better candidates. It means a re-index.
4. **Hybrid search:** keyword matching added to the meaning-based search, to bring in passages
   that contain the exact medical term.
5. **Query rewriting with a frontier model:** it rewrites the question into the book's wording,
   or writes a short imaginary answer that is used only for searching. Only the question leaves
   the machine, never book text, and the quote is still the stored passage. The patient-details
   screen would still apply. This is the strongest option and the one with the most moving parts.
6. **Overlapping chunks,** for the cases where the key fact sits in a neighbouring chunk. It
   means a re-index.

Not planned: sending the whole book to a model. It is far too large for one request and breaks
the rule that book text is sent in small pieces only.

## Licence

The code is released under the MIT licence (see `LICENSE`). The licence covers this code only:
it gives no rights to the reference book, which is not included, or to the re-ranker model,
which has its own licence and is downloaded separately.
