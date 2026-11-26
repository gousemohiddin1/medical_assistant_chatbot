# Spike decisions

* **Design:** `docs/designs/clinic_reference_assistant.md`, "Phase 1: the spike"
* **Status:** steps 1 to 11 are done (2026-11-26). Section 11 holds the evidence table and the author's decision: Gate: pass. Sections 4 and 8 are written in the order things happened, so earlier bullets can be superseded by later ones; the final result is in the first bullet of each.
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
* **Citation wording:** see the proposal under Finding 3 in section 3 ("eBook p. N (PDF M)").
* **Decision:** "no labels" is detected by checking for the `/PageLabels` key in the catalog (`"/PageLabels" in reader.trailer["/Root"]`), never from the label values, because the label values look like real labels when the key is missing. When the key is absent, the code returns an empty label for every page and the UI shows "PDF page N" only. This matches the design's `page_label` contract, which returns an empty string when the PDF has no labels.
* **Not measured:** nothing in this step.

## 3. Extraction results (step 3)

* **Scripts and date:** `spike/extraction.py` and `spike/common.py`, run 2026-11-22 with Python 3.13.7 and pypdf 7.1.1. Extraction mode: pypdf's default (`extract_text()` with no arguments). Output saved (git-ignored) in `data/cache/spike/step3_extraction.txt`.
* **Sample:** 44 pages (the 40 random indexes from `random.Random(1)`, plus indexes 0, 10, 20 and 4113; none of these collided with the random 40).
* **Result: pass.** In the sample there are 0 empty pages, 0 near-empty pages (under 100 non-space characters) and 0 pages that failed to extract.
* **Speed (sample):** mean 0.032 s per page, median 0.034 s, slowest 0.062 s.
* **Whole book (4,114 pages):** 165.4 s in total, 0.040 s per page (about 2.8 minutes). 0 empty pages, 0 near-empty pages, 0 failed pages. The design's earlier estimate was "about 2 minutes", so the measured time is about 40% longer.
* **Inspection pages** (indexes, 0-based; 20 pages):
  * *First 10 drawn from the random sample* (taken in draw order, which spreads them across the book; the design wording "in index order" could also be read as the 10 lowest indexes, which would sit at the front of the book): 1100, 516, 2089, 965, 4058, 3682, 3868, 3109, 1719, 768.
  * *Dosing pages chosen by the author by reading pages* (not with the dose pattern): 1805, 1269, 2416, 2068, 3547.
  * *Table pages chosen by the author by reading pages* (not with the table detector): 1807, 2415, 2054, 1259, 2235.
  * **Change to the plan, by the author (2026-11-22):** the plan's "5 pages with the highest share of digits" is replaced by the author's table pages. The digit-share ranking picked only pages of the back-of-book subject index (indexes 3706 to 4096, entries of topic names followed by page numbers), not tables.
  * The ground-truth labels live in `data/spike_labels.json` (git-ignored; page indexes and short phrases only).
* **Early observation (one inspected page, not a step 4 measurement):** random-sample page index 1100 has 63 lines, no blank lines, and bullet characters ("•") at the start of some lines. If blank lines are absent across the book, paragraph rule A (blank lines mark breaks) cannot work with the default mode. Step 4 measures this properly.
* **Draft cleanup v0** (used only for the inspection text): joins a word split by a hyphen at a line end when the next line starts in lowercase, and collapses runs of spaces. It does not join lines, normalize Unicode or touch paragraph breaks. It also joins real hyphens at a line end; step 5 is meant to find those cases.
* **Files written (git-ignored, under `data/cache/spike/`):** raw and draft-cleaned text for 15 pages, `inspection_pages.json` (group names and indexes), and `page_stats.json` (per page: index, label, non-space characters, digit share, failed; 356 KB).
* **Not measured:** nothing in this step. Findings 1 to 3 below were checked after the author reported them.

### Verified findings (the author's observations, checked 2026-11-22)

Checked with `spike/findings.py` over the cached text of all 4,114 pages. Output (counts only, git-ignored): `data/cache/spike/step3_findings.txt`.

**Finding 1: tables are not in this PDF. Confirmed, with a corrected count.**

* **743 pages** (18% of the book) contain a table placeholder, not the author's estimate of about 711. There are **872 placeholders** and 872 distinct table ids, up to 7 on one page.
* All 872 "Table N-N." captions in the whole book sit inside a placeholder. No caption appears anywhere with table content.
* The placeholder is split across lines by pypdf: a line holding only an opening bracket, then the caption line, then a line with the title and the closing bracket. Detection must collapse whitespace first.
* **Figures are the same.** 213 placeholders of the form "[Fig. N-N. Title]" also carry no content.
* One look-alike is not a placeholder: an in-text bracketed cross-reference with no title (for example "[ Table 281-1 ]" on index 3010).
* No dense numeric content outside the back-of-book index region: the highest digit share before index 3690 is 17.8% on index 3674 (label 3665, back matter), then 11.6% and 9.1%.
* The author's 5 table pages each hold 1 or 2 placeholders (indexes 1807, 2415, 2054, 1259: one each; 2235: two). The author's 5 dosing pages hold none, as expected.
* **Approved by the author on 2026-11-22 and applied to the design:** replace the table-garble flag and its thresholds with placeholder detection. A chunk is flagged when its text contains a table placeholder, found by a regular expression on whitespace-collapsed text. The answer then says that the passage refers to Table N-N, which is not in this PDF, and to check the book at the page. Step 8's table detector measurement becomes a regular-expression check (recall on the 5 table pages and the 872 placeholders, false hits on look-alikes) instead of labelled sets and thresholds.
* **Final form (author, 2026-11-22):** the check covers tables **and** figures. The answer says "This is in Table/Figure N-N, which is not in this PDF". A chunk with a placeholder and a dose is quoted with **both** notes (the dose note and "Related Table N-N is not in this PDF; full dosing may be there"). It is not withheld, so the design's stricter "see page N" path and the `see_page` status are removed.

**Finding 2: every page carries a watermark. Confirmed, and it has one more part than reported.**

* On all 4,114 pages the end of the text has the same parts, in this order: a line holding only an email address; a code line; a "personal use" line that repeats the same address; a notice line of legal wording; then a blank line. There is one distinct address and one distinct code in the whole file.
* `strip_watermark` (in `spike/common.py`) removes all of it: 177 to 178 characters per page. After stripping, **0 of 4,114 pages** show any watermark wording, the address or the code.
* The address and the code appear in **0 files** of the working tree outside `data/` and `.venv/`, in **0** spike output logs, and in **0 files** of the 2 commits in the git history (searched with values read at run time and never printed).
* They are present in the local caches under `data/` (`pages_raw.jsonl` and the `raw_*.txt` inspection dumps), which hold raw text by design and are git-ignored. The `clean_*.txt` dumps are stripped.
* **Approved by the author on 2026-11-22 (cleanup and tests):** Phase 2's cleanup removes the watermark before chunking. Add an index-time check that fails if any chunk contains the personal-use wording or an address-shaped string equal to the one stripped, and a test that no log record, eval file or response contains it.
* **Decided by the author on 2026-11-22:** the generic wording in committed stripping code is fine. The email address and the code must never appear in code, tests, fixtures or commits (tests use invented values).

**Running footer (observation for step 5).** After the watermark is removed, 4,104 of 4,114 pages (all except the 10 roman-numeral pages) end with a footer of the book title, the chapter title and the eBook page number. The page label appears among the last four lines on the same 4,104 pages. Cleanup should strip the footer, because it adds noise to chunks and repeats the page number.

**Finding 3: in-text page references use print-book pages. Confirmed, and the gap is not constant.**

* The text has 2,759 "p. N" or "pp. N" references on 1,657 pages (40% of pages).
* The author's example holds: the text on label 1797 says "Fibromyalgia on p. 375", and the first pages that contain the word in the body are labelled 466, 467 and 470 (a gap of 91).
* Of 117 references that name their topic ("See also TOPIC on p. N"), **0** have the topic at the top of the page labelled N. So the references do not use this PDF's labels.
* **The gap between the printed number and the label is not a fixed offset.** For the references where the topic appears at the top of a later page (67 references), the median gap is 78 when the printed page is below 500, 129 for 500 to 1499, 153 for 1500 to 2499, and 150 from 2500 up. Around print page 300 to 520 the sampled gaps are 81 to 97, which fits the author's 91. The heuristic is noisy, but the trend is clear. **No constant can convert a printed reference to a PDF label**, so the app must not try.
* **Approved by the author on 2026-11-22 and applied to the design:** citations read "eBook p. N (PDF M)", where N is the page label and M the PDF page. Add a fixed note when a quoted chunk contains a "p. N" reference: page references inside the quote are print-book pages and do not match this PDF's pages. 40% of pages contain such references, so how often the note appears is measured in step 8.

## 4. Paragraph rule (step 4)

* **Final result (author, 2026-11-25): no paragraph rule; chunking is sentence-based.** Rules A, B, B2 and B3 were tried by eye. B3 scored 9 wrong of 108 paragraphs (8.3%) on 12 pages, but the errors were structural (a label line followed by text that continues its paragraph), so the author stopped the check and chose the plan's fallback. The bullets below are in the order things happened; "rule B is the paragraph rule" and "still waiting for the author" are superseded.

* **Script and date:** `spike/paragraphs.py`, run 2026-11-22 on the 20 inspection pages (10 random, 5 dosing and 5 table pages chosen by the author). Extraction mode: pypdf's default. Layout mode was not tried: rule B as defined here does not use indentation, so layout mode is tried only if the author's check shows B needs it.
* **Input:** the page text after the watermark is removed and a draft footer strip (book title, chapter line and page label among the last four lines), then the draft hyphen join. Rule A: blank lines mark paragraph breaks. Rule B: a line that ends in `.`, `?` or `!` (a closing bracket or quote may follow), followed by a line that starts with a capital letter or a bullet, marks a break.
* **Rule A result (objective, no eye check needed): it cannot split paragraphs in this book.** 19 of the 20 pages have no blank line at all, so rule A returns the whole page as one paragraph. The 20th page (index 2068) has one blank line and gives 2. Any page with two or more real paragraphs therefore has wrong merges, so rule A fails the criterion (at most 1 wrong split or merge per 10 paragraphs).
* **Rule B paragraph counts per page:** 1 on the three back-of-book index pages in the random sample (indexes 4058, 3682, 3868: entries have no sentence ends), and 2 to 15 on the others. Dosing pages: 12, 9, 9, 10, 15. Table pages: 13, 12, 12, 11, 11 (the order of the author's lists). Random prose pages: 9, 4, 2, 10, 8, 9 and 3.
* **Observation about rule B:** it does not break after a heading, because a heading line has no sentence-ending punctuation. The heading ends up at the start of the paragraph that follows it, as in index 1805. The author decides whether that counts as a wrong merge.
* **Decision (author, 2026-11-22): rule B is the paragraph rule.** A heading that stays attached to the paragraph that follows it is not a wrong merge, because it helps retrieval. Rule A is rejected: it cannot split paragraphs in this book.
* **Update the same day:** the draft cleanup now puts each table or figure placeholder on one line before rule B runs. pypdf splits a placeholder across lines, and the full stop inside its caption made rule B break in the middle of it. The views and the template were regenerated. Rule B's counts changed on the 7 pages that have placeholders (index 965: 10 to 9; 3109: 8 to 7; table pages 1807: 13 to 12, 2415: 12 to 11, 2054: 12 to 11, 1259: 11 to 10, 2235: 11 to 9), and the counts in the bullet above for those pages are superseded.
* **Still waiting for the author:** the eye-check counts for rule B in `data/spike_labels.json` under `paragraph_checks`, from the regenerated views in `data/cache/spike/paragraphs_<index>.txt` and the regenerated template. The pass test is at most 1 wrong split or merge per 10 paragraphs, counted over all inspection pages together. The decision above stands unless the counts show a failure.
* **Change of rule (author, 2026-11-22): rule B2 replaces rule B for the remaining pages.** The author checked the first two pages with rule B and found it fails two ways. Pages checked: the one with 1091 printed at the bottom (9 paragraphs, 1 wrong split, 1 wrong merge) and the one with 507 (4 paragraphs, 0 wrong splits, 3 wrong merges): 5 wrong of 13 paragraphs, against the limit of 1 in 10. The two failures: rule B misses the break after a bullet list (a list has no full stop), and it breaks wrongly when a sentence ends exactly at the end of a full line.
* **Rule B2** adds two changes to rule B: (1) a break after the last bullet of a list, when the next line is not a bullet; (2) a sentence-end break only if the line ended early, meaning the next word would have fitted (the page width is the longest line on the page).
* **B2 was fitted on those two pages** and matches the author's confirmed breaks on them (no errors), so they are not counted as a test of B2. The test is pages 3 to 20.
* **Method:** `spike/paragraph_walk.py` lists, for each page, the places where B2 breaks (the author says whether a new paragraph starts there) and the places where a sentence ends and B2 did not break (the author says whether a new paragraph starts there). The counts are recorded in `data/spike_labels.json` under `paragraph_checks`. Progress is in `STATUS.md`.
* **A bug in B2 found on the page printed 1260 (author, 2026-11-22), and fixed:** B2 broke after any bullet line when the next line was not a bullet, even when that next line was the rest of the same bullet item (a bullet that wraps onto a second line). Two false breaks showed up on that page. The fix: after a bullet line, break only if the next line starts with a capital letter. It changes nothing on the 6 pages already counted (same paragraph counts), and on page 1260 it removes exactly the two false breaks. **The page printed 1260 exposed the bug, so it is recorded as a fitting page and is not counted as a test of B2**, like the pages printed 1091 and 507. Counted so far (the fixed rule gives the same counts): 6 pages, 43 paragraphs, 3 wrong (7.0%).
* **A second bug found while checking the page printed 1798 (2026-11-23):** the draft cleanup joins a word split by a hyphen at a line end, which glues two lines into one very long line. B2 takes the longest line on the page as the page width, so a glued line made the width look far too big. This distorted the pages printed 956 and 2059 (on 956 it hid the real break before "Treatment"). The design consequence for cleanup: **paragraph breaks must be found on the page's own lines, before any hyphen joining.** The hyphen join also deletes real hyphens ("Spray-and-stretch" became "Spray-andstretch"), which step 5 must handle.
* **State of the check:** the author's confirmed true breaks are stored for 13 pages in `data/spike_labels.json` (`truth_breaks`). B2 as it was: 10 wrong of 88 paragraphs on the 10 counted pages (11.4%), over the limit. Candidate **B3** (paragraph breaks on the page's own lines, plus a heading rule): 7 wrong of 88 (8.0%). The heading rule was shaped by pages already seen, so this is partly in-sample. How near the right edge a line may end and still count as full cannot be tuned cleanly (slack 0: 8.0%, 4: 6.8%, 8: 9.1%, 12: 11.4%).
* **Placeholders:** on the page printed 1798 the author confirmed that the table placeholder is its own block (a break before and after it). Neither B2 nor B3 breaks around a placeholder. These two breaks are kept separate from the tally.
* **Decision (author, 2026-11-23): B3 is adopted for the remaining pages.** B3 = paragraph breaks found on the page's own lines (watermark and footer removed, placeholders on one line, **no hyphen join**), using B2's rules (a break after a sentence end only when the line ended early, meaning the next word would have fitted; a break after a bullet list when the next line starts with a capital letter) **plus a heading rule**: a sentence end followed by a heading (a short line, at most 50 characters, no end punctuation, starting with a capital letter) always gets a break, even when the line is nearly full. Implemented in `spike/paragraphs.py` (`breaks_rule_b3`). On the 10 counted pages B3 scores 7 wrong of 88 (8.0%); excluding the pages that shaped it (the pages printed 759, 956 and 2059) it scores 5 of 66 (7.6%). The heading rule and the glued-line fix were shaped by pages already seen, so part of this is in-sample. **The remaining table pages (2406, 2045, 1250, 2226) are the first pages B3 has not seen.**
* **Table pages checked with B3 (author, 2026-11-25):** the page printed 2406: 12 paragraphs, 0 wrong. The page printed 2045: 10 paragraphs, 2 wrong splits (A2 "Cyclooxygenase-2 (COX-2) inhibitors…" continues the "Aspirin-sensitive asthma:" paragraph; A7 "GERD may be an important contributor…" continues the "Pregnant women:" paragraph). B3 tally after those two pages: **9 wrong of 108 paragraphs (8.3%; limit 10%)** on 12 pages; excluding the pages that shaped B3, 7 of 86 (8.1%). The page printed 1250 was shown but not answered; the page printed 2226 was not shown.
* **Decision (author, 2026-11-25): the eye check stops here and B3 is not adopted as the chunking rule.** The author's reason: the errors are structural. A label or heading line ("Pregnant women:") is followed by text that continues its paragraph, and a short line before the next sentence looks like a paragraph end. The measured rate on 12 pages was 8.3%, under the 10% limit, so the reason is the kind of error, not the number. The author set the plan's fallback: **sentence-based chunking, no paragraph rule** (sentences grouped to about 500-800 characters, never crossing a page). Paragraph results stay in `data/spike_labels.json` (`truth_breaks` for 15 pages) and `spike/paragraphs.py` for reference.
* **Findings that carry into cleanup (step 5):** (1) the lines must still be split into sentences on the page's own lines before any hyphen join, because a glued line distorts everything that uses line length; (2) a table placeholder can sit **between paragraphs** (pages printed 1798, 2045) or **in the middle of a sentence** (pages printed 2406 and probably 1250): cleanup lifts the placeholder out of the sentence and rejoins the sentence around it, and keeps the placeholder as its own item; (3) a line that holds only link text can extract as an empty line ("see Table 191-2." on the page printed 2045); (4) the hyphen join deletes real hyphens.
* **Design status (2026-11-25):** the author approved the sentence-chunking proposal and the design was updated (revision note item 4, chunking rules 1-7, flow diagram, `index.py` contract, step 4 and step 6 text).

## 5. Cleanup rules and Unicode normalization form (step 5)

* **Script and date:** `spike/cleanup.py`, run 2026-11-25 over all 4,114 pages. It prints counts and a few short examples; it judges nothing. The word lists come from the book itself (34,510 plain words, 4,565 hyphenated compounds, counted in running text, leaving out the fragment at the end of a split line).
* **Cleanup order (proposed):** (1) strip the watermark and the page footer; (2) put each placeholder on one line; (3) work on the page's own lines: find heading lines here, before any join; (4) join split words (rule below), the micro-unit lines, and all other lines with a single space; (5) collapse runs of spaces; (6) Unicode form.
* **Hyphen at a line end before a lowercase start: 809 cases in the whole book.** The old draft cleanup removed the hyphen in all of them (863 by its own pattern) and so deleted real hyphens ("Spray-and-stretch" became "Spray-andstretch"). With the book as its own dictionary: **27 are real split words** (glued word seen elsewhere, e.g. "non-|neoplastic", "ade-|nocarcinomas"), **610 are real hyphens** (the hyphenated form is seen elsewhere, e.g. "retinol-|binding"), and **172 are in neither list.** I proposed joining the unknown cases. The data says the opposite: of the 172, 148 have two ordinary words on both sides ("cross-|references", "Single-|nerve", "blind-|loop"); only about 10 look like real splits ("wash-|cloths"). **Rule used: join (drop the hyphen) only when the glued word is attested in the book and the hyphenated form is not (or is rarer); otherwise keep the hyphen.** That drops a hyphen in 27 cases and keeps it in 782. A real split word that keeps its hyphen ("wash-cloths") costs a little retrieval; a deleted real hyphen changes a quote.
* **Micro units:** all 652 μ (U+03BC) sit on a line of their own. Joining the μ line to the unit letters that follow (no space between them) gives "30 μg/day" in 647 cases; after cleanup 318 "N μg" forms are found and 0 "μ g" forms remain.
* **Superscripts:** joining lines with a space gives "mg/m 2" (29 uses). This is the form the step 8 dose pattern must accept.
* **Blank lines inside a page:** 71 pages have one; 116 follow a line that does not end a sentence (broken link text such as "see Table 191-2."). Cleanup treats blank lines as nothing (all lines are joined with a space).
* **Placeholders:** 1,002 placeholders have text above and below them; **439 (44%) sit in the middle of a sentence** (no sentence end above, lowercase text below, for example "…during catabolic | [Table 1-1. …] | states (eg, starvation…"). The cleanup rule from section 4 (lift the placeholder out of the sentence, rejoin the sentence, keep the placeholder as a flag on the chunk) is therefore needed on almost half the placeholders, not an edge case.
* **Pages with no text after cleanup: 10** (the labels i and ii, and body pages 195, 454, 462, 1912, 2241, 2687, 2737 and 3317, which hold only the watermark and footer, 82 to 102 characters). They produce no chunks. Step 3 counted no near-empty pages because its limit was lower than the footer length.
* **Unicode form: NFC changes no page. NFKC changes 14 pages**: it turns the horizontal ellipsis (33 uses) into three dots and the acute accent U+00B4 (16 uses) into a space plus a combining accent, which alters the text. **Proposal: use NFC (no change in this book) and do not apply NFKC.** The book already uses the Greek mu (U+03BC), so no mapping is needed for units.
* **Checks after cleanup:** 0 pages still hold the watermark notice; 0 hold a newline (one text per page).
* **Decision (author, 2026-11-25): both approved.** Hyphen rule: join only when the glued word is attested in the book and the hyphenated form is not (or is rarer); otherwise keep the hyphen. Unicode form: NFC, no NFKC.

## 6. Embedder name, token limit, chunk minimum and maximum or leading-window size (step 6)

* **Facts read from the installed Chroma code, no download (2026-11-25):** the default embedder is `ONNXMiniLM_L6_V2`, model name `all-MiniLM-L6-v2`, run with onnxruntime. Chroma's code sets the tokenizer to **truncate at 256 tokens** and pads to 256, so anything past 256 tokens is silently ignored. The model file is fetched from `https://chroma-onnx-models.s3.amazonaws.com/all-MiniLM-L6-v2/onnx.tar.gz` and checked against a fixed SHA-256 value.
* **Model cache check:** `~/.cache/chroma/onnx_models/` did not exist before the first load, so the first load downloads the model (size and time recorded below once measured).
* **Download (author approved, 2026-11-25):** `onnx.tar.gz` 79.3 MB (83,178,821 bytes), downloaded and extracted in 3.2 s; Chroma's SHA-256 check passed (a mismatch raises an error). Files: `model.onnx` 90.4 MB, `tokenizer.json` 0.7 MB. Location: `~/.cache/chroma/onnx_models/all-MiniLM-L6-v2/` (outside the repository).
* **Prototype chunker:** `spike/chunker.py` (step 5 cleanup, placeholder lifted out, sentences packed to a maximum, never crossing a page; tokens counted with the model's tokenizer, truncation off; limit 256 tokens). Sentence guard: no cut after a number or after e.g., i.e., vs., approx., etc., Fig., No., Dr., St., Jr., Sr., cf., ca., spp., Inc. (it prevents 2,282 of 105,271 cuts in the book).
* **Result at the design's maximum of 800 characters:** random sample (165 chunks): **8 over 256 tokens (4.8%; limit 5%)**; whole book (18,240 chunks): **433 over (2.4%)**. Median chunk 723 characters and 163 tokens; 95th percentile 204 tokens. 121 non-last chunks (0.7%) are under the 500-character minimum.
* **Table (whole book):** max 800: 18,240 chunks, 433 over; 700: 20,772, 433 over; 600: 24,361, 433 over; 500: 29,503, 433 over; 400: 37,745, 433 over; 300: 51,845, 433 over. **Lowering the maximum does not remove a single over-limit chunk** and raises the chunk count and the number of short chunks (non-last chunks under 500 characters: 121 at 800, 5,960 at 600, 25,133 at 500).
* **Cause of every over-limit chunk: pages with no sentences.** 421 of the 433 are on the back-of-book index (printed page 3600 and later) and 12 are on the table of contents (roman pages iii to viii and similar): each such page is one "sentence" of 8,500-9,200 characters and about 7,000 tokens (dot leaders and page numbers). **Body pages have 0 chunks over the limit at a maximum of 800.** The "single sentence over max" count equals the over-limit count for the same reason.
* **Pass test result: pass (4.8% on the sample), but the pass is a coincidence of the sample** (it holds 8 index or contents pages). Counting only body pages the share is 0. Whether to index the table of contents and the back-of-book index at all is the open design question from the eye check; excluding them removes all 433.
* **Decision (author, 2026-11-25): both adopted.** Minimum 500 and maximum 800 characters stay. The table of contents and the back-of-book index (including the drug-name list) are not indexed: the design now has an `excluded_ranges` setting, and step 10 finds the boundary pages.
* **Proposal (adopted above):** keep minimum 500 and maximum 800 (no change); exclude the table-of-contents pages and the back-of-book index (and the drug-name list) from indexing; find the boundary pages in step 10. If the author wants them indexed, they need their own rule (split at the leader dots), because 800 characters does not fix them.

## 7. Chroma version, cosine setting, `upsert`, batch size, telemetry setting, fake-embedder interface (step 7)

* **Script and date:** `spike/chroma_check.py`, run 2026-11-25. It builds throwaway collections under `data/cache/spike/chroma_test` (git-ignored, deleted at the start of each run).
* **Version:** chromadb 1.5.9.
* **Cosine distance:** a new collection uses **L2 by default** (`'space': 'l2'`). Cosine is set at creation with `configuration={"hnsw": {"space": "cosine"}}`; the collection then reports `'space': 'cosine'`. Check with three test vectors: distance to itself 0.0, at a right angle 1.0, opposite 2.0, as cosine distance should be.
* **`upsert` overwrites:** writing id "a" three times (the second and third time with new text) leaves a count of 3 and the newest text. Re-running the index does not duplicate chunks.
* **Maximum batch size:** 5,461 (`client.get_max_batch_size()`). A batch of 5,462 is rejected with a clear error ("Batch size of 5462 is greater than max batch size of 5461"); a batch of exactly 5,461 is accepted. The design's `chroma_batch_size` should stay well below that (proposal: 500).
* **Telemetry:** `Settings(anonymized_telemetry=False)` is accepted and read back as `False`. This check shows the setting, not that no network call is made.
* **Fake embedder:** a class with `__call__(input)`, a static `name()`, `get_config()` and a static `build_from_config()` is accepted by `create_collection`, `upsert` and `query`. It needs no model and no download. Chroma's own default embedder was used only in the sample test below.
* **Decision (author, 2026-11-25): step 7 passes.**
* **Pass test result: pass** (cosine configurable, `upsert` overwrites, fake embedder accepted).
* **Five sample queries** (my throwaway queries, not the author's; real embedder, cosine, 214 chunks from the sample, dose and table pages, front and back-of-book index pages left out): best distances: aspirin-sensitive asthma **0.320** (the right page, 2045); epinephrine in cardiac arrest **0.249** (right page, 2406); atropine for asystole **0.482** (right page, 2406, but not the chunk about asystole); lupus nephritis (not in the sample, a near miss) **0.447** (a chunk on rashes that mentions lupus); sourdough bread (unrelated) **0.847**.
* **What the distances show:** an unrelated question is far (0.85 or more) and good matches are 0.25 to 0.48, but **a near miss (0.447) is as close as a true match (0.482)**, so a distance cutoff alone cannot separate "the book has it" from "the book mentions the word". This is what the Milestone 2 chunk selection and the cutoff calibration with the author's real questions must address; the cutoff is not set from this test. Page 11 (the abbreviation glossary) appears in results for the lupus query and is a candidate for exclusion with the index pages (step 10).

## 8. Dose pattern, table input and thresholds, page-edge rule and rates (step 8)

* **Placeholder check (run 2026-11-25, `spike/detectors.py`): pass.** Draft pattern for cleaned text: `\[ ?(Table|Fig\.) (\d+-\d+)\. [^\]]*(?:\]|$)`. Whole book: **872 table and 213 figure placeholders on 885 pages**, matching step 3's counts. Each of the author's five table pages matches (1, 1, 1, 1 and 2 placeholders). 1,084 placeholders have a line break inside in the raw text; after cleanup no line starts a placeholder without closing it. The pattern does not match the look-alikes: 597 other bracketed spans (such as "[s]", "[HIV]", "[COPD]", "[GM-CSF]"), 1,270 in-text "Table N-N" references with no brackets, or the test strings "[see Table 1-1]", "[Table 1-1]", "(Table 1-1. Title)" and "[1]".
* **Finding: a placeholder can lose its closing bracket.** Three captions are cut by the page footer ("[ Fig. 274-2. Level of intrauterine growth … and head" on page 2916, and the Fig. 279-1 caption on page 2986), because the caption continues on the next page. The draft pattern treats the end of the page as the closing bracket. The first version of the pattern required the bracket and found 211 of 213 figure placeholders. The lift-out in the chunker (`spike/chunker.py`) needs the same rule, and a page's last unclosed caption is lifted out to the end of the page.
* **Dose labelling rules (author, 2026-11-26):** durations (min, h, days, wk, mo), ages (yr) and percentages of patients or populations = neither. U = measurements: sizes (cm, μm), lab values (mEq/L, /mL, /HPF, INR), temperature, angles, radiation dose (mSv), blood product units, O2 saturation. D = any amount of a drug or treatment to give, including product strengths applied to the patient (lidocaine 5% patch, 1% hydrocortisone cream, tobramycin 15 mg/mL drops) and prescribed electrolyte or fluid amounts.
* **First sheet marked (69 chunks):** 20 dose and 12 units-no-dose (37 neither). The sets need 30 each, so `spike/label_sheet.py more` added 70 candidates (L070 to L139: 30 from the pages next to the dosing pages and 40 more random body chunks, chosen without the dose pattern) in `data/cache/spike/label_sheet_more.txt`. Dose and page-edge checks wait for the marks.
* **Second sheet marked (L070 to L139, author, 2026-11-26):** 12 dose and 13 units-no-dose. Totals: **32 dose chunks (target 30: reached) and 25 units-no-dose chunks (target 30)**, from 139 chunks shown. Added labelling rules: defibrillation energy (joules, joules/kg) = U; enteral feeding (kcal/mL, mL/h) = U; a fluid named only by strength with no amount (0.9% saline, 0.45% saline) = U; "2 to 2.5 times the IV dose" with no amount = neither. A third sheet of 25 random candidates (L140 to L164, `data/cache/spike/label_sheet_more_140.txt`) was added for the units set.
* **Draft dose pattern frozen (2026-11-26), before it was run on any label:** `DOSE` in `spike/detectors.py` (one number or range, then mg, g, μg, mcg, mL (each with up to two per-tails kg, m 2, day, d, h, hr, min, dose, mL), L, unit(s), U, IU, mEq, mmol, drop(s), tablet(s), tab(s), capsule(s), puff(s), spray(s) or patch; lab tails such as mg/dL, mEq/L and ng/mL do not match; a percent strength matches only before a product word such as patch, cream, gel, solution, drops). On made-up strings: 0 misses and 0 false hits of 14 and 11 test strings. Any change after the first run on the author's labels is recorded as tuning.
* **Third sheet marked (L140 to L164, author, 2026-11-26):** 4 dose and 8 units-no-dose. Added rules: radiation therapy dose (Gy) = U; urine output in mL/kg/h = U; a diagnostic drug given to the patient (secretin 2 μg/kg IV) = D. Final sets: **36 dose chunks and 33 units-no-dose chunks** (of 164 shown; 95 neither). Chunks are those the step 6 chunker makes at a maximum of 800 characters.
* **Dose check, first run of the frozen pattern on the labels (2026-11-26, `spike/detectors.py`): pass.** It misses **0 of 36** dose chunks (limit 10%) and flags **5 of 33** units-no-dose chunks (15%; limit 20%). No change was made to the pattern after seeing the labels. The five false hits: "100 units" (printed p.1273), "8 L" (p.148, a fluid volume), "2500 g" (p.1732, a weight), "0.5 to 1 mL/kg/h" (p.2442, urine output) and "50 mL/h" (p.72, enteral feeding). A weight, a volume or a rate looks like a dose to any pattern that reads only number and unit; the cost of a false hit is an extra "verify against current labeling" note. A chunk that holds both a unit and a dose counts as a dose chunk.
* **Pattern size in the book:** at a maximum of 800 characters there are 17,448 body chunks (index and contents pages left out); **1,884 (11%) match the dose pattern**.
* **Page-edge numbers before labelling:** of the 1,884 dose chunks, **617 (33%) are first or last on their page**. The draft rule flags 156 first chunks (they start in lowercase) and 134 last chunks (they have no final . ? !): **290 flags**, about 15% of all dose chunks. The pass test is at most 2% of dose chunks (38) cut at a page edge, so the true cut rate decides it. The labelling sheet is `data/cache/spike/edge_sheet.txt`: 40 page breaks picked at random (pool of 626) from the dose chunks at a page edge, picked without the rule; the author marks each as cut or not cut, and dose-cut when the dose or a list of doses continues.
* **Page-edge marks, first version (author, 2026-11-26): 3 cut of 40.** Fifteen items looked mid-sentence in the text and were not marked, so the author re-checked all 40 and sent a full list.
* **Page-edge marks, final (author, 2026-11-26): 22 cut of 40, 6 dose-cut** (E010, E014, E018, E022, E035, E038). The final list replaces the first one in full (E001 and E005 are no longer marked cut). Notes: E026 is an orphaned heading at a page end, not counted as a cut; E035 is a dosing regimen that continues across the break (counted dose-cut); E039 is feeding amounts that continue (cut only, per the enteral-feeding rule); E007 shows the next page repeating the last sentence of the previous page.
* **Page-edge result: fail on the 2% limit.** Estimated over the 626 dose chunks at a page edge: cut 55% (95% range 40% to 69%). Over all 1,884 dose chunks: **cut 18.3% (13.2% to 23.0%); dose-cut 5.0% (2.3% to 9.7%)**. The limit is 2% of dose chunks cut at a page edge. The design says the author decides the policy when the rate is above the limit (for example a stronger note on page-edge chunks that contain a dose).
* **The draft flag works against the final marks:** it flags 21 of the 40 items and 20 are real cuts (precision 95%); it catches 20 of the 22 cuts (recall 91%). The two it misses (E025, E034) end with a full stop and the next page starts with a capital (a list or section continues). Across the book it flags 290 of the 1,884 dose chunks (15%). The sample has 40 items, so these rates are rough.
* **Duplicated text across a page break:** the design assumed none. In 3,558 consecutive body page pairs, 27 (0.8%) open with text (the first 50 characters) that is already at the end of the previous page, for example the pages printed 23, 463 and 619 (not all are true repeats: a phrase can occur twice). A true repeat gives two chunks, one on each page, with the same sentence; this does not break citations. It matters only for the eval (two chunks can match one question).
* **Policy (author, 2026-11-26): option 2.** Keep the draft flag as the "may continue" cue, and for a flagged chunk that also has the dose warning add a separate labelled box with a snippet of the neighbouring page (start of the next page, or end of the previous page) from the raw-page cache, not part of the quote. Rejected: merging chunks across a page break (it gives a citation two pages). The design is updated (CUJ 7, the page-edge note, the response model).
* **Step 8 result:** placeholder check pass; dose check pass (0 of 36 missed, 5 of 33 flagged); page-edge check fail on the 2% limit with the policy above. The gate decision in section 11 is the author's.


## 9. Time, chunk count and size estimates (step 9)

* **Scripts and date:** `spike/timing.py` (2026-11-26) and a larger one-off run of the same code on about 800 pages. Embedder: Chroma's default (local, onnxruntime). All times are on the author's machine.
* **Chunk count (whole book, body pages only, maximum 800 characters; contents and back-of-book index left out):** 3,591 body pages (printed page below 3600 with text) give **17,448 chunks** and 11,563,724 characters: 3,220 characters per page, 4.86 chunks per page, 663 characters per chunk. The sample (35 pages, 157 chunks) gives 4.5 chunks per page, so it agrees within about 8%. The design's guess was about 12,000 chunks; the real count is 45% higher.
* **Embedding time:** 7.0 to 7.7 ms per chunk: 157 chunks in 1.2 s, and 3,805 chunks (pages labelled 200 to 999) in 26.8 s with the Chroma write included (7.0 ms per chunk). The first call (model load) takes 0.17 s. Whole book: 17,448 x 7.0 ms = **2.0 minutes** to embed and write.
* **Other times:** extraction 165 s (step 3, 0.040 s per page); cleanup of the whole book 2.9 s; chunking 0.5 s. **Whole index time: about 5 minutes.** The 200-page development slice would take about 10 seconds.
* **Disk:** Chroma folder per chunk shrinks as the collection grows: 12.1 kB (157 chunks), 10.9 kB (1,000), **7.1 kB (3,805, 26.9 MB)**. A floor estimate for 17,448 chunks is 7 kB x 17,448 = **about 124 MB** (it should fall a little further with size). Raw-page cache (`pages_raw.jsonl`, with the watermark): 14.3 MB. Embedder model on disk: about 170 MB (outside the repository, step 6). Everything generated sits under `data/` or `~/.cache/`, both outside git.
* **Meaning for the plan:** the full book indexes in about 5 minutes, so the development slice is for writing and checking the question file by hand (the author reads about 200 pages), not for speed. The settings hash still rebuilds the collection when a setting changes, which now costs about 2 minutes of embedding.
* **No threshold in the design for this step;** the author decides whether the numbers change the plan.

## 10. Slice ranges proposed (step 10)

* **Script and date:** `spike/boundaries.py` and one-off checks, 2026-11-26. Ranges below are 1-based PDF pages (PDF page = printed page + 10, as in step 2).
* **Part 1: excluded ranges (proposal, for the author's approval).**
  * **PDF pages 1 to 62** (labels i to x and printed 1 to 52): the table of contents (labels iii to x, dot leaders and page numbers, no sentences), the cover, title page, editor and contributor lists, the preface and the abbreviation glossary (printed 9 to 11, the glossary that matched the lupus query in step 7). The first body page is PDF page 63 (printed 53, "1 - Nutritional Disorders, Chapter 1. Nutrition: General Considerations").
  * **PDF pages 3678 to 4114** (printed 3668 to 4104): Appendix III, the trade-name list (printed 3668 to 3694), and the back-of-book index (from printed 3695, "Index Note Page numbers in italics…", to the end). Pages with names and page numbers, no sentences.
  * **Appendices I and II (PDF pages 3674 to 3677; unit-conversion tables and the lab-values introduction with placeholder tables): excluded at the author's request.** The last indexed page is PDF page 3673 (printed 3663, the end of "The Dying Patient").
  * **Result of the exact ranges (with the appendices excluded):** 3,611 pages indexed, **17,636 chunks** (maximum 800 characters), **1 over 256 tokens** (printed p. 3567: a 1,236-character bulleted passage that begins "Tabular approach", 322 tokens). The step 6, 8 and 9 numbers used a stand-in rule (printed page below 3600) that included the front matter (printed 1 to 52) and left out body pages 3600 to 3663; against the exact ranges the chunk count rises from 17,448 to 17,636 (1.1%), so the time and size estimates in section 9 grow by about the same amount (index time about 5 min, Chroma folder about 125 MB). The dose and page-edge rates are unchanged to the precision measured.
  * **Setting values:** `excluded_ranges = ((1, 62), (3674, 4114))`.
* **Part 2: slice proposal (for the author's approval): 5 ranges, 188 pages, 1-based PDF pages.** Chosen by where topics sit in the book (keyword counts per 40-page block, placeholders per block), not with the dose pattern.
  1. **PDF 1241 to 1280** (printed 1231 to 1270; Chapter 127 "Allergic and Other Hypersensitivity Disorders", start of Chapter 128): the most anaphylaxis text in the book (emergency-related); table placeholders (7), 30 dose chunks; contains the author's table page (printed 1250) and dose page (printed 1260).
  2. **PDF 1801 to 1840** (printed 1791 to 1830; the end of the pain chapter, then Chapters 172 to 174, cerebral lobes, stroke, coma): analgesic and opioid dosing and many table placeholders (19); contains the author's dose page (printed 1796) and table page (printed 1798).
  3. **PDF 2041 to 2080** (printed 2031 to 2070; Chapters 191 to 194, asthma first): the densest asthma text (120 mentions); 12 placeholders, 24 dose chunks; contains the author's table page (printed 2045) and dose page (printed 2059).
  4. **PDF 2401 to 2440** (printed 2391 to 2430; Chapters 222 to 225, the critically ill patient, **cardiac arrest**, respiratory arrest): the emergency section, the most table placeholders of any 40-page block (27), 29 dose chunks; contains the author's table page (printed 2406) and dose page (printed 2407).
  5. **PDF 3646 to 3673** (printed 3636 to 3663; Chapters 351 to 353, medicolegal and financial issues, **the dying patient**): 28 pages of ordinary prose with no tables and opioid and symptom-control dosing.
* **Why these satisfy the design's list:** ordinary prose (range 5, and the prose between tables in the others); a region with many table placeholders (range 4, then range 2); a dosing passage (every range; ranges 2, 3 and 4 hold the author's dose pages); an emergency-related section (range 4, and range 1 for anaphylaxis); **overlapping topics in different chapters** (opioid and analgesic dosing in range 2 and in range 5; epinephrine in anaphylaxis, range 1, and in cardiac arrest, range 4; asthma in range 3 and aspirin-sensitive asthma and allergy in range 1).
* **Total:** 188 pages, 977 chunks (199 + 204 + 210 + 215 + 149), 66 placeholders (7 + 19 + 12 + 27 + 1) and 113 dose chunks (30 + 20 + 24 + 29 + 10). Embedding the slice takes about 7 seconds (977 x 7 ms).
* **Chapter names by range (from each page's running footer):** 1. PDF 1241-1252 Ch. 126 Immunodeficiency Disorders; 1253-1272 Ch. 127 Allergic & Other Hypersensitivity Disorders; 1273-1280 Ch. 128 Transplantation. 2. PDF 1801-1812 Ch. 171 Pain; 1813-1821 Ch. 172 Function & Dysfunction of the Cerebral Lobes; 1822-1834 Ch. 173 Stroke; 1835-1840 Ch. 174 Coma & Impaired Consciousness. 3. PDF 2041-2044 Ch. 190 Diagnostic & Therapeutic Pulmonary Procedures; 2045-2057 Ch. 191 Asthma; 2058-2072 Ch. 192 Chronic Obstructive Pulmonary Disease; 2073-2079 Ch. 193 Sleep Apnea; 2080 Ch. 194 Pulmonary Embolism. 4. PDF 2401-2410 Ch. 222 Approach to the Critically Ill Patient; 2411-2420 Ch. 223 Cardiac Arrest; 2421-2431 Ch. 224 Respiratory Arrest; 2432-2440 Ch. 225 Respiratory Failure & Mechanical Ventilation. 5. PDF 3646-3649 Ch. 350 Rehabilitation; 3650-3656 Ch. 351 Medicolegal Issues; 3657-3664 Ch. 352 Financial Issues in Health Care; 3665-3673 Ch. 353 The Dying Patient. (This corrects the first proposal, which named range 1 as starting in Ch. 127 and range 5 as starting in Ch. 351.)
* **Where the author's labelled pages fall:** table page printed 1250 and dose page printed 1260: Ch. 127 (range 1); dose page printed 1796 and table page printed 1798: Ch. 171 Pain (range 2); table page printed 2045: Ch. 191 Asthma and dose page printed 2059: Ch. 192 COPD (range 3); table page printed 2406 and dose page printed 2407: Ch. 223 Cardiac Arrest (range 4).
* **Check against the author's list (2026-11-26):** prose, in every range; a dosing passage, in ranges 1 to 5 (113 dose chunks); an emergency section, Ch. 223 Cardiac Arrest and Ch. 224 Respiratory Arrest (range 4) and anaphylaxis in Ch. 127 (range 1); table placeholders, 66 in the slice (range 4 holds 27, range 2 holds 19); **near-miss pairs (overlapping topics): Ch. 191 Asthma and Ch. 192 COPD, adjacent chapters in range 3 that share bronchodilator and corticosteroid treatment; epinephrine in anaphylaxis (Ch. 127, range 1) and in cardiac arrest (Ch. 223, range 4); opioid and symptom-control dosing in Ch. 171 Pain (range 2) and Ch. 353 The Dying Patient (range 5).** The author's fallback (swap in Ch. 191 + Ch. 192 and Ch. 223) is not needed: those chapters are already in ranges 3 and 4.
* **Decision (author, 2026-11-26): approved.** Excluded ranges `(1, 62)` and `(3674, 4114)` (Appendices I and II added). Slice: the five ranges above, confirmed against the list; no swaps.

## 11. Gate decision

**Evidence (written 2026-11-26 from sections 1 to 10; the author decides):**

| Criterion (design) | Measured | Threshold | Result |
| --- | --- | --- | --- |
| Environment installs (step 1) | Python 3.13.7; chromadb 1.5.9, onnxruntime 1.32.0, pypdf 7.1.1 import and run | Installs on a supported Python | Pass (section 1) |
| Page labels (step 2) | 4,114 pages; PDF page = printed page + 10; single run | Labels read correctly | Pass (section 2) |
| Extraction (step 3) | Whole book, 0 failed pages, 165 s; 10 pages hold only footer and watermark | No failed pages | Pass (section 3) |
| Paragraph rule (step 4) | Best rule B3: 8.3% wrong on 12 pages; errors structural | At most 10%, or fall back | Fallback: sentence chunking (section 4) |
| Cleanup (step 5) | 809 line-end hyphens: 27 joined, 782 kept; units and placeholders joined; NFC | Rules recorded | Done (section 5) |
| Embedder token limit (step 6) | 1 of 17,636 chunks over 256 tokens with the exclusions (433 without) | At most 5% over | Pass (section 6) |
| Chroma (step 7) | Cosine set at creation; `upsert` overwrites; fake embedder accepted; max batch 5,461 | All three | Pass (section 7) |
| Placeholder pattern (step 8) | 872 tables and 213 figures, no look-alike matches | Counts match step 3 | Pass |
| Dose pattern (step 8) | 0 of 36 missed; 5 of 33 flagged | At most 10% missed, 20% flagged | Pass |
| Page-edge cuts (step 8) | 18.3% of dose chunks cut (5.0% dose-cut); draft flag precision 95%, recall 91% | At most 2% | **Fail**, handled by the author's policy: cue plus a neighbouring-page snippet for flagged dose chunks |
| Time and size (step 9) | About 5 min to index; about 125 MB | No threshold | Recorded |
| Excluded ranges and slice (step 10) | Pages 1-62 and 3674-4114 excluded; 5 slice ranges, 188 pages | Proposal present | Approved by the author |

* **The design's three failure paths:** the embedder limit cannot be met (it can: 1 chunk over); chromadb does not install on a supported Python (it does); dose cuts at page edges are too frequent (they are, and the policy decision for it was taken in step 8).
* **Not measured:** that Chroma makes no outbound network call (only that the telemetry setting is off); the cutoff for "no answer" (it is set later from the author's real questions; the step 7 test shows a near miss as close as a true match); how often a duplicated sentence across a page break produces two matching chunks (0.8% of page pairs open with repeated text).
* **Carried into Phase 2:** sentence chunker with a heading kept with the next sentence, an unclosed caption at a page end lifted out, the hyphen rule and the unit join from section 5, an abbreviation list; the page-edge cue plus the `continuation` snippet; `excluded_ranges` and the slice ranges as settings; Python 3.13 in CLAUDE.md. Open from earlier: a CLAUDE.md rule about printed page numbers was proposed and not yet approved.
* **Checks on this file (2026-11-26):** the watermark's email and code do not appear in it; the longest run of words shared with the book is 9 (a chapter heading); the other shared runs are at most 6 words.

**Gate: pass** (author, 2026-11-26). Reason: the embedder fits (1 chunk of 17,636 over the limit), Chroma behaves as the design needs, and the placeholder and dose detectors are inside their limits. The page-edge check failed its 2% limit (18.3% of dose chunks cut at an edge), which the design treats as a "decide the policy" path, and the author chose the policy in step 8 (the cue plus a neighbouring-page snippet for flagged dose chunks). The paragraph rule fell back to sentence-based chunking, as planned. Phase 2 may start.

* **Dose pattern, changed in Phase 2 Task 6 (2026-11-26):** the frozen pattern (section 8) did not match amount forms with a per-tail after `units`, `U`, `IU`, `mEq` or `mmol` ("80 units/kg", "20 mEq/kg", "100 IU/day", "0.5 units/kg/h"). A check over the whole book found 95 such matches missed (21 "units/kg", 12 "mEq/kg", 9 "mEq/day", 9 "mmol/day", 8 "units/h", 7 "unit/kg", 6 "IU/day", and others). These forms now allow the same per-tails as mg and mL; lab tails (U/L, mmol/L, units/dL) still do not match. This is tuning after the first run on the author's labels, and the labelled result is unchanged: 0 of 36 dose chunks missed, 5 of 33 units-no-dose chunks flagged (15%). The canonical pattern is `DOSE` in `app/extract.py`.

