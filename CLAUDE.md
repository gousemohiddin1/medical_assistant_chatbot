# Clinic Reference Assistant
Chat-with-docs app for a fictional clinic's staff: index one medical
reference PDF (Merck Manual, in data/), ask questions, get verbatim
quotes citing document + page.
Learning project: local use only; the PDF and the Chroma index are
git-ignored, never committed; not for real patient use.
Design: docs/designs/clinic_reference_assistant.md (source of truth);
decisions: concepts_brief.md.

## Stack
- Python 3.13, FastAPI backend, Streamlit UI, Chroma vector store
- Milestone 1 is retrieval-only (Step A). Milestone 2 adds the
  Anthropic call (chunk-id selection). Compare it against Step A.
- Approved libs: pypdf, chromadb, pytest, ruff, httpx

## Commands
- Run API: uvicorn app.main:app --reload
- Run UI: streamlit run ui/app.py
- Test: pytest
- Lint: ruff check . --fix && ruff format .

## Structure
- app/ backend, ui/ frontend, tests/, data/ Merck PDF (gitignored)

## Rules
- API keys from .env only, never hardcode
- Every answer cites document + page; say "I don't know" if not found
- Answer only from the indexed book, never from model memory
- No diagnosis or patient-specific advice; dosing only as quoted,
  with its citation
- UI shows a "not medical advice" note; emergency-type questions get
  a "contact a clinician / emergency services" reply
- Never store or log patient data; no question text in logs by
  default (local DEBUG flag only); no real patient info in tests
- Add a test for every new function; no new libraries without asking

## Workflow
- One task at a time, then stop and explain what you built
- Run lint and tests before saying a task is done; fix failures first
- I'm learning: explain non-obvious code in plain English

## Status log
- Read STATUS.md at the start of every session (create if missing)
- After every task update it: Done, In progress, Next,
  Blockers/decisions, and a dated one-line log entry; keep it short

## Maintaining this file
- Keep under ~50 lines; details belong in the design doc
- If I correct you on the same thing twice, propose a new rule
- If the stack, commands or structure change, update this file
