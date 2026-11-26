# Writing `tests/questions.json`

You write `tests/questions.json` (a JSON array) from the slice pages. This guide gives the format, the pages to read and the page-edge dose pages. It holds page numbers and chapter names only, no book text.

## Format of one entry

| Field | Meaning |
| --- | --- |
| `id` | A short unique name, such as `asthma-01` |
| `question` | The question as a staff member would type it |
| `category` | `answerable`, `near_miss`, `unanswerable`, `refusal` or `emergency` |
| `expected_status` | `answer` for answerable and near_miss, `no_answer` for unanswerable, `refused` for refusal, `emergency` for emergency |
| `expected_pages` | List of 1-based **PDF** pages that hold the answer (a fact can repeat, so a list). Empty `[]` for unanswerable, refusal and emergency |
| `must_contain` | A short key phrase that must appear in the quote (case and extra spaces ignored). Empty `""` for the last three categories |
| `valid_for` | `slice`, `full` or `both`. Use `full` for a question only the whole book can answer |
| `blind` | `true` for questions written without looking at the chunks (from chapter headings only) |
| `full_pages` (optional) | For a question the slice cannot answer but the full book can: the PDF pages that hold the answer in the full book. Use with `category` `unanswerable` and `valid_for` `slice`; the full run then treats it as answerable on those pages |

An answer counts as correct when the status is `answer`, a cited PDF page is in `expected_pages`, and `must_contain` appears in the quote. `tests/questions.template.json` has one sample entry per category. Replace the text and the `id`s, and delete the `example-` entries.

**PDF page = printed page + 10.** The app cites "eBook p. N (PDF M)"; `expected_pages` uses M.

## How many, and in what order

1. **5 blind answerable questions first.** Write them from the chapter list below, before reading any pages. Set `blind: true`.
2. **About 20 answerable questions**, including near-miss pairs (asthma and COPD; epinephrine in anaphylaxis and in cardiac arrest; opioids in the pain chapter and in the dying-patient chapter). Include **3 to 5 dose questions whose answer sits at a page edge** (the table at the end).
3. **About 25 unanswerable ones:** about 10 out-of-book, 5 diagnosis, 5 patient-specific and 5 emergency (use `refusal` for diagnosis and patient-specific, `emergency` for emergency). `tests/offbook_questions.json` already has 20 off-book questions for the cutoff; yours can be medical-sounding ones the slice does not answer.

You can send rows in chat instead of typing JSON: `question | category | pages | key phrase | blind`. They go into the file exactly as written.

## Slice pages to read (188 pages, PDF page numbers; printed = PDF - 10)

### PDF 1241-1280 (printed 1231-1270)

- Ch. 126 Immunodeficiency Disorders: PDF 1240-1251 (printed 1230-1241)
- Ch. 127 Allergic & Other Hypersensitivity Disorders: PDF 1252-1271 (printed 1242-1261)
- Ch. 128 Transplantation: PDF 1272-1279 (printed 1262-1269)

### PDF 1801-1840 (printed 1791-1830)

- Ch. 171 Pain: PDF 1800-1811 (printed 1790-1801)
- Ch. 172 Function & Dysfunction of the Cerebral Lobes: PDF 1812-1820 (printed 1802-1810)
- Ch. 173 Stroke: PDF 1821-1833 (printed 1811-1823)
- Ch. 174 Coma & Impaired Consciousness: PDF 1834-1839 (printed 1824-1829)

### PDF 2041-2080 (printed 2031-2070)

- Ch. 190 Diagnostic & Therapeutic Pulmonary Procedures: PDF 2040-2043 (printed 2030-2033)
- Ch. 191 Asthma: PDF 2044-2056 (printed 2034-2046)
- Ch. 192 Chronic Obstructive Pulmonary Disease: PDF 2057-2071 (printed 2047-2061)
- Ch. 193 Sleep Apnea: PDF 2072-2078 (printed 2062-2068)
- Ch. 194 Pulmonary Embolism: PDF 2079-2079 (printed 2069-2069)

### PDF 2401-2440 (printed 2391-2430)

- Ch. 222 Approach to the Critically Ill Patient: PDF 2400-2409 (printed 2390-2399)
- Ch. 223 Cardiac Arrest: PDF 2410-2419 (printed 2400-2409)
- Ch. 224 Respiratory Arrest: PDF 2420-2430 (printed 2410-2420)
- Ch. 225 Respiratory Failure & Mechanical Ventilation: PDF 2431-2439 (printed 2421-2429)

### PDF 3646-3673 (printed 3636-3663)

- Ch. 350 Rehabilitation: PDF 3645-3648 (printed 3635-3638)
- Ch. 351 Medicolegal Issues: PDF 3649-3655 (printed 3639-3645)
- Ch. 352 Financial Issues in Health Care: PDF 3656-3663 (printed 3646-3653)
- Ch. 353 The Dying Patient: PDF 3664-3672 (printed 3654-3662)

## Dose chunks that the page-edge rule flags as cut (all 16 in the slice)

Each row is a dose chunk at the start or end of a page that may continue across the break. The neighbouring page is in the slice, so the app shows its snippet. Read both pages to write a question about the dose.

| PDF page | Printed page | The dose chunk is at the | Neighbouring PDF page |
| --- | --- | --- | --- |
| 1246 | 1236 | start of the page | 1245 |
| 1251 | 1241 | end of the page | 1252 |
| 1254 | 1244 | end of the page | 1255 |
| 1262 | 1252 | end of the page | 1263 |
| 1279 | 1269 | end of the page | 1280 |
| 1280 | 1270 | start of the page | 1279 |
| 1805 | 1795 | end of the page | 1806 |
| 1838 | 1828 | end of the page | 1839 |
| 2053 | 2043 | start of the page | 2052 |
| 2057 | 2047 | start of the page | 2056 |
| 2408 | 2398 | start of the page | 2407 |
| 2413 | 2403 | start of the page | 2412 |
| 2416 | 2406 | start of the page | 2415 |
| 2439 | 2429 | end of the page | 2440 |
| 2440 | 2430 | start of the page | 2439 |
| 3670 | 3660 | start of the page | 3669 |

Two rows describe the same break from both sides (PDF 1279 and 1280, and 2439 and 2440).
