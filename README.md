# Clinic Reference Assistant

A learning project: a chat-with-docs assistant for a fictional clinic's staff. It indexes one
medical reference PDF (the Merck Manual, 19th edition, kept in `data/`) and answers a question
with a verbatim quote and its page. Local use only. Not for real patient use and not medical
advice. The PDF and the search index are git-ignored and never committed.

Design: `docs/designs/clinic_reference_assistant.md`. Spike results:
`docs/designs/spike_decisions.md`. Project rules: `CLAUDE.md`.

## Setup

All commands run from the repository root.

```bash
python3.13 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Put the PDF at `data/medical_diagnosis_manual.pdf`.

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
| `CLINIC_RERANK` | on | `0` turns the local re-ranker off (Step A, distance only) |
| `CLINIC_DEBUG` | off | `1` adds the question text to the log |
| `CLINIC_API_URL` | `http://127.0.0.1:8001` | Where the UI finds the API |

The other settings (chunk sizes, excluded pages, slice ranges) live in `app/config.py`.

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

Start the API first, then the UI. After a new index is built, restart the API: it reads the index once at startup.

The API uses port 8001 because port 8000 is often taken by other projects. If 8001 is also in use, start the API on another port and tell the UI where it is:

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8002
export CLINIC_API_URL=http://127.0.0.1:8002
streamlit run ui/streamlit_app.py
```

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
beat the local re-ranker, which is why the re-ranker stays the default.
