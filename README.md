# Clinic Reference Assistant

A learning project: a chat-with-docs assistant for a fictional clinic's staff. It indexes one
medical reference PDF (the Merck Manual, 19th edition, kept in `data/`) and answers a question
with a verbatim quote and its page. Local use only. Not for real patient use and not medical
advice. The PDF and the search index are git-ignored and never committed.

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
| `CLINIC_SELECTOR` | `local` | `llm` makes a model (via OpenRouter) pick the chunk; needs `OPENROUTER_API_KEY` |
| `CLINIC_MODEL` | `anthropic/claude-haiku-5.5` | The OpenRouter model id for the selector |
| `CLINIC_TOOL_CHOICE` | `force` | `auto` for models that reject a forced tool call (Sonnet 5.5) |
| `CLINIC_RERANK` | on | `0` turns the local re-ranker off (distance only) |
| `CLINIC_DEBUG` | off | `1` adds the question text to the log |
| `CLINIC_API_URL` | `http://127.0.0.1:8001` | Where the UI finds the API |
| `OPENROUTER_API_KEY` | none | Only for the selector and `--compare`; keep it in `.env` |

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
2. **Search.** The 5 closest passages by cosine distance (`app/search.py`, Chroma).
3. **Re-rank.** A small local model scores each passage against the question. The best score
   picks the passage, and a score of at least 1.75 is needed to answer (`app/rerank.py`). If the
   model is missing the app uses the distance cutoff (0.38) instead.
4. **Optional model selector.** With `CLINIC_SELECTOR=llm` a model picks one of the five by id
   or says none (`app/select.py`). It never writes the quote.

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

## Observability

Every request writes one JSON line (see Privacy) and returns the same detail in its `trace`.
The "Why this result" panel shows it: the rule, the gate, the top passages with scores, the
cutoff, the model's pick or fallback, and the time taken (total, search, re-rank, model).
`search` includes embedding the question. `python -m app.logs` summarizes a log file: how many
questions ended in each status, which rules fired, which gate and selector were used, the median,
95th-percentile and longest time per stage, and model tokens. `GET /health` shows whether the
index, the re-ranker and the selector are ready. There are no dashboards or alerts, and the log
files are not rotated.

## How it was built: the Elephant-Goldfish Model

The project was planned and reviewed with the Elephant-Goldfish Model (EGM), a workflow for
Claude Code. The idea: the **Elephant** is the main session that holds the whole conversation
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

## Results (2026-11-26)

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

## Licence

The code is released under the MIT licence (see `LICENSE`). The licence covers this code only:
it gives no rights to the reference book, which is not included, or to the re-ranker model,
which has its own licence and is downloaded separately.
