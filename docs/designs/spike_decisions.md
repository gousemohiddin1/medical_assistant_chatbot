# Spike decisions

* **Design:** `docs/designs/clinic_reference_assistant.md`, "Phase 1: the spike"
* **Status:** in progress. Steps 1 and 2 of 11 are done. Sections 3 to 11 are filled in as their steps complete.
* **Rule:** this file is committed, so it holds page indexes and short phrases only, never book text. Anything not measured is written as "not measured" with the reason.

## 1. Python and library versions (step 1)

* **Date and machine:** 2026-11-22, macOS (Darwin), libraries resolved to the latest versions on that date.
* **Python:** 3.13.7 (`/opt/homebrew/bin/python3.13`), in `.venv/`.
* **`python3.12`:** not installed. Other versions found: 3.13.7 and 3.14.7 (the default `python3`). `uv` is installed at `~/.local/bin/uv`.
* **Decision (author, 2026-11-22):** use the installed 3.13 and change the project's Python version in `CLAUDE.md` and the design from 3.12 to 3.13. Fall back to `uv python install 3.12` only if chromadb or onnxruntime failed to install on 3.13, and record why here.
* **Result:** `pip install` of pypdf, chromadb, fastapi, uvicorn, streamlit, httpx, pytest and ruff succeeded on 3.13 with no errors. `import chromadb`, `import onnxruntime` and `import pypdf` all work. **The step 1 pass criterion is met. No fallback was needed.**
* **Why 3.12 was the original target:** the project's `CLAUDE.md` set it. The earlier scratch install ran on 3.14 and reached only pypdf, so chromadb on 3.14 is still untested. It is not needed now.

| Library | Version |
| --- | --- |
| pypdf | 7.1.1 |
| chromadb | 1.5.9 |
| onnxruntime (pulled in by chromadb) | 1.32.0 |
| fastapi | 0.165.0 |
| uvicorn | 0.54.0 |
| streamlit | 1.67.0 |
| httpx | 0.28.1 |
| pytest | 9.2.0 |
| ruff | 0.17.6 |

**Notes for Phase 2 (`requirements.txt`):**

* `pip freeze` below is the verbatim output, so Phase 2 can pin from it. The transitive packages include `python-dotenv` and `python-multipart`, which other libraries pulled in. The design does not use them in Milestone 1 (`python-dotenv` is not loaded and is deferred to Milestone 2, and there is no upload endpoint), but they are installed as dependencies.
* Both `httpx` 0.28.1 and `httpx2` 2.16.2 are installed. `httpx2` came in as a dependency of another package. The design's approved library is `httpx`.

<details><summary>pip freeze (verbatim, 2026-11-22)</summary>

```text
aiohappyeyeballs==2.7.1
aiohttp==3.14.5
aiohttp-retry==2.9.1
aiosignal==1.4.0
altair==6.3.0
annotated-doc==0.0.7
annotated-types==0.8.0
anyio==4.16.0
attrs==26.1.0
bcrypt==5.0.0
build==1.6.1
certifi==2026.11.20
charset-normalizer==3.5.2
chromadb==1.5.9
click==8.5.1
durationpy==0.11
fastapi==0.165.0
filelock==4.3.0
flatbuffers==25.12.19
frozenlist==1.8.0
fsspec==2026.9.0
googleapis-common-protos==1.76.0
grpcio==1.85.3
h11==0.16.0
hf-xet==1.8.0
httpcore==1.0.9
httpcore2==2.16.2
httptools==0.9.0
httpx==0.28.1
httpx2==2.16.2
huggingface_hub==2.4.0
idna==3.20
importlib_resources==7.1.0
iniconfig==2.3.1
itsdangerous==2.2.0
Jinja2==3.1.6
jsonschema==4.26.0
jsonschema-specifications==2025.9.1
kubernetes==37.0.3
markdown-it-py==4.3.0
MarkupSafe==3.0.4
mdurl==0.1.2
mmh3==5.3.1
multidict==7.2.1
narwhals==2.29.0
numpy==2.5.5
oauthlib==4.0.1
onnxruntime==1.32.0
opentelemetry-api==1.45.2
opentelemetry-exporter-otlp-common==0.66b2
opentelemetry-exporter-otlp-proto-common==1.45.2
opentelemetry-exporter-otlp-proto-grpc==1.45.2
opentelemetry-proto==1.45.2
opentelemetry-sdk==1.45.2
opentelemetry-semantic-conventions==0.66b2
orjson==3.13.0
overrides==7.7.0
packaging==26.3
pandas==3.1.1
pillow==13.0.0
pluggy==1.7.0
propcache==0.5.4
protobuf==7.36.2
pyarrow==26.0.1
pybase64==1.5.2
pydantic==2.14.4
pydantic-settings==2.16.3
pydantic_core==2.50.5
pydeck==0.9.3
Pygments==2.21.0
pypdf==7.1.1
PyPika==0.51.1
pyproject_hooks==1.3.3
pytest==9.2.0
python-dateutil==4.0.0
python-dotenv==1.2.4
python-multipart==0.0.34
PyYAML==6.0.4
referencing==0.37.0
requests==2.34.2
requests-oauthlib==2.0.0
rich==15.0.0
rpds-py==2026.9.1
ruff==0.17.6
shellingham==1.5.4
starlette==1.10.0
streamlit==1.67.0
tenacity==9.2.1
tokenizers==0.23.3
tqdm==4.70.1
truststore==0.10.5
typer==0.29.2
typing-inspection==0.4.5
typing_extensions==4.16.0
tzdata==2026.6
urllib3==2.8.0
uvicorn==0.54.0
uvloop==0.23.0
watchfiles==1.3.0
websocket-client==1.9.2
websockets==17.4
yarl==1.25.1
```

</details>

## 2. Page-label behaviour, including the unlabelled case (step 2)

* **Script and date:** `spike/labels.py`, run 2026-11-22 with pypdf 7.1.1. Output saved (git-ignored) in `data/cache/spike/step2_labels.txt`.
* **Result: pass.** The page count is 4,114 and all four anchors match: index 0 gives "i", index 10 gives "1", index 20 gives "11", and index 4113 gives "4104".
* **Label kinds:** 10 roman-numeral labels (indexes 0 to 9) and 4,104 decimal labels (indexes 10 to 4113). No other kinds, no empty labels, and no label is used by more than one page.
* **Offset:** one single run covers all decimal labels (indexes 10 to 4113). The PDF page (counting from 1) equals the printed page plus 10, so the 0-based index equals the printed page plus 9. There are no gaps or changes of offset, including in the appendices and the index at the back.
* **The real PDF has the `/PageLabels` key** in its catalog.
* **Unlabelled test PDF** (3 blank pages built with pypdf): the `/PageLabels` key is **absent**, and `reader.page_labels` returns `['1', '2', '3']`. It returns decimal strings. It does not return empty strings and does not raise.
* **Decision:** "no labels" is detected by checking for the `/PageLabels` key in the catalog (`"/PageLabels" in reader.trailer["/Root"]`), never from the label values, because the label values look like real labels when the key is missing. When the key is absent, the code returns an empty label for every page and the UI shows "PDF page N" only. This matches the design's `page_label` contract, which returns an empty string when the PDF has no labels.
* **Not measured:** nothing in this step.

## 3. Extraction results (step 3)

Not yet measured: step 3 has not run.

## 4. Paragraph rule (step 4)

Not yet measured: step 4 has not run.

## 5. Cleanup rules and Unicode normalization form (step 5)

Not yet measured: step 5 has not run.

## 6. Embedder name, token limit, chunk minimum and maximum or leading-window size (step 6)

Not yet measured: step 6 has not run.

## 7. Chroma version, cosine setting, `upsert`, batch size, telemetry setting, fake-embedder interface (step 7)

Not yet measured: step 7 has not run. Chroma version installed: 1.5.9.

## 8. Dose pattern, table input and thresholds, page-edge rule and rates (step 8)

Not yet measured: step 8 has not run.

## 9. Time, chunk count and size estimates (step 9)

Not yet measured: step 9 has not run.

## 10. Slice ranges proposed (step 10)

Not yet measured: step 10 has not run.

## 11. Gate decision

Not yet decided: the author writes "Gate: pass" or "Gate: fail" with a reason here after step 11.
