# Stage 7: Critic Review (round 1)

* **Target:** `docs/designs/clinic_reference_assistant.md`, feature range lines 1 to 406
* **Date:** 2026-11-22
* **Reviewers (all three completed):** `egm-design` and `egm-structural` (both against `feature-spec-standard.md`), and `egm-style` (no standard). Each ran in a fresh context with only the design document and no extra context files.
* **Result:** no Blockers. After merging overlaps, 12 Major issues and 17 Nits remain. Raw counts: design 8 Major and 4 Nit; structural 4 Major and 6 Nit; style 8 Major and 15 Nit.

Finding ids use `<reviewer>-1-<number>` with the reviewer's own numbering: `D` is design, `S` is structural, `Y` is style. Line numbers are those the reviewers saw.

## Corrections made by the main session

* **Style findings 7 and 24 are wrong on one point.** The style reviewer says the page example "p. 91 (PDF page 100)" is consistent with the anchors. It is not. Index 10 is label "1" on PDF page 11, so PDF page equals printed page plus 10, and printed page 91 is PDF page 101. The Stage 6 comprehension reviewer's finding 19 was right, and that fix is still open in the document.
* **Design finding 7 is partly wrong.** It says there is no request size limit on `question`. The design sets a 1,000-character limit in its settings table and on `POST /ask`. The bind address gap in that finding is real.
* **Style finding 7 ("nine files") raised no discrepancy.** The reviewer confirmed the count matches, and rated it a Nit in the body.

## Major issues (merged)

### M1. No consolidated Risks & Mitigations section
*S1, D (summary), partly Y5.*
The standard asks for failure modes, security implications, scalability limits and mitigations. Risks are spread across Non-Functional Requirements, Open Questions and inline caveats, with no mapping from risk to mitigation. Risks that appear nowhere as risks: a partial or stale index (M8), emergency or refusal phrasing the rules cannot see, what happens if the spike gate fails, and the API bind address (M12).
*Suggested change:* add a short Risks & Mitigations table that points to the existing mitigations and names the missing ones.

### M2. The flow checks the index before the emergency rules
*S2, and Stage 6 comprehension finding 8.*
Step 0 of the flow opens the collection and stops with `unavailable` if it is missing, before step 1 runs the emergency and refusal rules. This contradicts the stated order (emergency, then refusal, then retrieval). A first-person emergency question asked while the index is missing or stale would get "rebuild the index" and not the fixed emergency reply. The `unavailable` row also lists "empty, or built with different settings", which the flow never checks as written.
*Suggested change:* run the rule check first. Only open the collection after the rules pass.

### M3. Alternative F is rejected for a mandate, not a trade-off
*D1, S3, Y18.*
The reason given is "the project's stack includes FastAPI", which restates the constraint and does not answer the stated pros (one process, no HTTP layer to debug). The stated cons (no second client, no `/health`) are speculative for one local user. Alternative D has a similar thin reason ("could be revisited later").
*Suggested change:* state the actual trade-off (the cost of a second process and an HTTP layer against what it buys), or state plainly that the stack was fixed by the author and the alternative is out of scope.

### M4. "100% of displayed quotes equal the stored text" has no measurement and proves little
*S4, Y1, Stage 6 comprehension finding 14.*
The goal has no matching output in the Evaluation section, so there is no stated way to measure it. It is also true by construction, because the app prints stored text. The real risk, that the stored text differs from the book, is measured by nothing. The cleanup also does Unicode normalization (which can change characters such as ligatures, "µ" and minus signs in doses) and rejoins hyphenated words, so a real hyphen at a line end ("beta-" then "blocker") would be lost. The Goals text for `see_page` also does not say which text the key phrase is searched in.
*Suggested change:* drop or rewrite the goal, add a check that compares stored text with the cache for a sample of pages, and state how the cleanup treats real hyphens and dose symbols.

### M5. Evaluation leakage, sample size and missing bounds
*D3, D4, Stage 6 comprehension findings 4 and 5.*
The cutoff is tuned on the same questions that then judge it. Only 5 blind questions exist, and the design does not say they are excluded from calibration. After the full-book re-tune, the "unchanged" questions are no longer an independent check. With about 20 answerable questions, one question moves a percentage by 5 points, and "0 false answers" supports no statistical claim. No acceptable bound is given for false refusals or false emergencies, and "every refusal and emergency case handled correctly" covers only the author's own cases.
*Suggested change:* state that blind questions are excluded from calibration, state the limits of these sample sizes, state what decision each threshold drives, and give an acceptable bound (or an explicit "to be decided at the first baseline") for false refusals and false emergencies.

### M6. No gate criterion for dose cuts
*D8.*
A chunk cut inside a dose can keep the number and lose the unit, or the reverse. Then neither the dose warning nor the `see_page` path fires, and a partial dose is shown as a clean quote. This is the most safety-relevant failure of the chunker. The spike item only asks which cuts it makes in dosing text, with no pass criterion.
*Suggested change:* give the spike gate an explicit criterion for the rate of dose cuts on dosing pages, and add a test case for it.

### M7. Unsupported figures, and a contradiction inside one bullet
*Y3, Y4, D5, D6.*
"About 0.03 seconds per page", "about 2 minutes to extract", "a few tens of megabytes at most" and "12,000 to 30,000 chunks" are stated without a source. The Performance bullet says "Not measured yet" and then gives the two timing figures. "At most" is an upper bound with no evidence. The chunk estimate has no arithmetic behind it. "A few seconds" for a question has no target or measuring point.
*Suggested change:* label each as an estimate, show the arithmetic where there is one, and use one hedging convention throughout. Name a response-time target or mark it a spike item.

### M8. An interrupted index run leaves a partial index with no signal
*D6.*
Writes overwrite by id, and the collection takes its name from the settings hash. A run that stops halfway leaves a partial collection under the correct name, and the app answers from it with no warning. The manifest that would catch this is deferred, but the risk is not written down, and the eval cannot detect it.
*Suggested change:* record it as a named risk, with a manual check at minimum (print the chunk count and page count after indexing and compare them with the expected figures).

### M9. Safety claims are stronger than the evidence
*Y2, D9, D4.*
"No step can alter a quote after storage" is true only after storage, since cleanup happens before. "Never" and "zero" claims about an unbuilt, untested system should be scoped. The fixed emergency message does not say who is contacted for a fictional clinic or which "emergency services" number applies. The design also does not say that an urgent question the rules miss will get a normal answer or "I don't know".
*Suggested change:* scope the claims to "the app does not modify stored text after indexing", and state in the safety limits that a missed urgent question gets an ordinary result.

### M10. The same rules and caveats are stated several times, with different wording
*Y5, Y8, Y12, S7, S10.*
The warning rules appear in Goals, CUJ 5 and the Warnings section, with slightly different wording ("see page N" versus "Check the book at page N", and two wordings of the page-edge cue). The "best-effort rules" caveat appears four times, and the "stored passage can read as advice" caveat twice. The "Decisions this plan rests on" list restates the Goals. Goals carry implementation detail (threshold lists, file counts) that duplicates the Technical Plan and Evaluation. Each repeat is a place that can drift. Milestone 2 failure handling and the pass-threshold placeholder note are each stated twice.
*Suggested change:* keep each rule or caveat once, in the section that owns it, and cross-refer from the others. Keep the message wording only in the message constants.

### M11. Hedges that read as certainties
*Y6.*
"Will wrongly cut after abbreviations", "will give false alarms" and "both are guesses" state unmeasured outcomes as fact. Where the spike measures the item, the text should say "may" and name the measurement and the gate decision it feeds.
*Suggested change:* use "may" for unmeasured outcomes and point each one to its spike measurement.

### M12. The API bind address is not stated
*D7.*
"The API listens on the local machine only" has no mechanism. `POST /ask` has no authentication, and responses carry `raw_page_text`, which is copyrighted book text. If the service were bound to a non-loopback address, that text would be exposed.
*Suggested change:* state the bind address (loopback) as a requirement and as a manual check.

## Nits (merged)

* **"Rejected by author:" prefix on every alternative** (D1, S5, Y17): it repeats the Author field and adds no information. Drop it or state it once in the section lead.
* **Headings differ from the standard's names** (S6): "The Problem" for "Problem Statement", "Technical Plan (Architecture)" for "Proposed Architecture".
* **Section order** (S7): Additional Resources before Future Improvements, and Open Questions before the CUJs.
* **External references are plain code spans with no version** (S8, D11, Y20): `concepts_brief.md`, `zoom_out_report.md` and `CLAUDE.md`, plus "eleven decisions", "the seven-lens review" and "the latest revision". A fresh reader cannot follow or verify them. Use relative links or drop the counts.
* **Naming of the same outcome** (S9): "I don't know" in the Overview and Goals, "no answer found in the reference" and `no_answer` elsewhere.
* **`.env` loading in Milestone 1** (D2): `config.py` reads an environment flag and the design mentions `.env`, while `python-dotenv` is Milestone 2 only. State whether `.env` loading is needed in Milestone 1. Uvicorn is also not assigned to a file.
* **Status "Proposed" with a provisional schema** (D10): the chunk rules, schema and cutoff are provisional until the spike. The Status field should say so.
* **Cutoff tie and empty collection** (D12): the design does not say whether the cutoff comparison is strict, or what happens when the search returns zero hits.
* **Vague counts** (Y13, Y14): "about 200 pages", "several ranges", "about 20", "about 25", "obviously off-book". Give a number of ranges, a minimum count, and say what makes a question off-book (a subject outside medicine).
* **Filler and subjective wording** (Y10, Y11, Y16): "a lookup tool, not a chat tool", "stay small enough to learn from", "reads naturally", "tends to tidy the PDF's broken text", "a hope instead of a property", "Safer". Rewrite as measurable statements or mark unsupported behaviour claims as expectations.
* **"One test file per source file"** (Y15): implies tests for `config.py` and `main.py`. Confirm or state exceptions.
* **Naming of the hash** (Y23): "settings hash", "hash of the settings", `<hash>`. Use "settings hash" throughout.
* **Deferred items listed twice** (Y22): in the brief's section 6 and in Future Improvements. Keep one.
* **Hash inputs as a list** (Y21): the paragraph naming eight inputs is hard to read.
* **Rollout repeats the hash mechanism** (Y19): refer to the earlier section.
* **Terminology for top-1 and `see_page`** (Y1, also M4): state once which text is searched for the key phrase.
* **Problem-section overgeneralisation** (Y9, kept): "Searching a 4,114-page PDF for exact words misses paraphrases" is stated as fact. Low priority.

## Checked and kept

* All five required areas of the feature-spec standard are present and substantive: Problem, Goals and Non-Goals, Architecture, Alternatives.
* The data-egress statement for Milestone 2 names a concrete decision (style reviewer: keep).
* The unverified-figure flags on the embedder limit and download size are properly hedged and tied to a gate decision.
* The best-effort disclaimer drives a concrete UI statement (style reviewer: keep once).

## Stage 6 findings still open in the document

The Stage 6 comprehension findings have not been applied. These overlap with this round: the wrong page example (comprehension 19), the check-order contradiction (M2), the shared cache path for the slice and full indexes (12), who opens the collection and when (9), what counts as a dose (10), no spike pass criteria (6), and `see_page` dropping warnings (13).
