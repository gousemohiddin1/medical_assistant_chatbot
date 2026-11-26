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

Settings are read from the shell environment only. **A `.env` file is not loaded** in
Milestone 1, so export the variables in the shell before running a command:

| Variable | Default | Meaning |
| --- | --- | --- |
| `CLINIC_SCOPE` | `slice` | `slice` (five page ranges, 188 pages) or `full` (the whole book) |
| `CLINIC_DEBUG` | off | `1` adds the question text to the log |
| `CLINIC_API_URL` | `http://127.0.0.1:8000` | Where the UI finds the API |

The other settings (chunk sizes, excluded pages, slice ranges) live in `app/config.py`.

## Commands

| Task | Command |
| --- | --- |
| Run the API | `uvicorn app.main:app --host 127.0.0.1 --port 8000` |
| Run the UI | `streamlit run ui/streamlit_app.py` |
| Test | `pytest` (`pytest -m realpdf` also opens the real PDF) |
| Lint | `ruff check . --fix && ruff format .` |
| Build the index | `python -m app.index` |
| Evaluate | `python -m app.eval [--calibrate]` |

The API, UI, index and eval commands are added by later tasks.
