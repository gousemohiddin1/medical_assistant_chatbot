# Clinic Reference Assistant
Chat-with-docs app for a fictional clinic's staff: index one medical reference PDF (Merck
Manual, in data/), ask questions, get verbatim quotes citing document + page.
Learning project: local use only; the PDF and the Chroma index are git-ignored, never
committed; not for real patient use.
Design: docs/designs/clinic_reference_assistant.md (source of truth); decisions: concepts_brief.md.

## Stack
- Python 3.13, FastAPI backend, Streamlit UI, Chroma vector store
- Default: vector + BM25 search, rare-word check, local re-ranker (fully local); an answer shows the best passage and
  2 alternates. Milestone 2 (opt-in OpenRouter chunk picker) was measured: no clear gain
- Approved libs: fastapi, uvicorn, streamlit, httpx, pypdf, chromadb, pytest, ruff,
  onnxruntime, tokenizers, huggingface_hub (re-ranker; numpy comes with it), python-dotenv

## Commands
- Run API: uvicorn app.main:app --host 127.0.0.1 --port 8001
- Run UI: streamlit run ui/streamlit_app.py
- Test: pytest (pytest -m realpdf opens the real PDF)
- Lint: ruff check . --fix && ruff format .
- Index / eval / logs: python -m app.index; python -m app.eval [--calibrate] [--no-rerank]
  [--compare]; python -m app.logs
- Re-ranker model (~91 MB, once): python -m app.rerank --download; CLINIC_RERANK=0 = off

## Structure
- app/ backend, ui/ frontend, tests/, data/ (gitignored), spike/ throwaway scripts

## Rules
- API keys (OPENROUTER_API_KEY) from .env only, never hardcode or log
- Every answer cites document + page; say "I don't know" if not found
- Cite as "eBook p. N (PDF M)", never the in-text "p. N" references
- Answer only from the indexed book, never from model memory
- No diagnosis or patient-specific advice; dosing only as quoted, with its citation
- UI shows a "not medical advice" note; emergency-type questions get a "contact a
  clinician / emergency services" reply
- Never store or log patient data; no question text in logs by default (local DEBUG flag
  only); no real patient info in tests
- Add a test for every new function; no new libraries without asking

## Workflow
- One task at a time, then stop and explain what you built
- Run lint and tests before saying a task is done; fix failures first
- I'm learning: explain non-obvious code in plain English

## Status log
- Read STATUS.md at the start of every session (create if missing)
- After every task update it: Done, In progress, Next, Blockers/decisions, and a dated
  one-line log entry; keep it short

## Maintaining this file
- Keep under ~50 lines; details belong in the design doc
- Same correction twice: propose a new rule; stack, commands or structure change: update this
