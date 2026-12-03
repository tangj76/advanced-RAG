# Roche ClinicalTrials.gov corpus: working log

A running record of how the Markdown RAG corpus is built from the Roche ClinicalTrials.gov export,
which studies are in it and why, and what we found along the way. Update it at every step.

## Goal

Convert the studies behind the 50-question TISL benchmark into one Markdown file per study, so the
repo's RAG notebooks (notebook 04 reads a folder of `.md` files) can answer the benchmark
questions. Add other Roche studies as distractors so retrieval is realistic rather than trivial.

## Inputs

| File | What it is | Tracked in git |
| --- | --- | --- |
| `ClinicalTrials.gov Scrape/outputs/scrape/roche_studies.json` (written by that project's scraper; the build's default `--studies`) | 5,718 studies, ClinicalTrials.gov API v2 format, 447 MB. Snapshot `versionHolder` 2026-11-30; last updates range 2005-06-24 to 2026-11-30. | No, under the Scrape project's ignored `outputs/` |
| `v2_TISL Advanced RAG - 50-Question Evaluation Benchmark - v2 with answers.csv` (repo root) | 50 questions with gold answers. Columns: Category, Target Resource / Guardrail, Generalized Template, Concrete Example (the question), Answer, Inquiry ID, Study ID, ClinicalTrials.gov ID. | No, git-ignored |

## Corpus membership

### Core studies (have benchmark questions): 25

From the `ClinicalTrials.gov ID` column (cells can hold several IDs, e.g. `NCT07169578, NCT07170150`):
20 unique NCT IDs across 38 references; 19 are in the JSON. Six more come from the `Study ID`
column. Source of truth: the `role = core` rows of `roche_ctgov/selection.csv`.

| NCT ID | Acronym | Status in JSON | How selected |
| --- | --- | --- | --- |
| NCT03424005 | Morpheus-panBC | RECRUITING | NCT column |
| NCT04108156 | Pagoda (Susvimo PDS) | ACTIVE_NOT_RECRUITING | Study ID GR40550 |
| NCT04552899 | STARSCAPE | TERMINATED | Study ID WA42293 |
| NCT04853251 | Belvedere | ACTIVE_NOT_RECRUITING | NCT column |
| NCT04929223 |  | RECRUITING | NCT column |
| NCT04961996 | (lidERA) | ACTIVE_NOT_RECRUITING | NCT column |
| NCT05169515 |  | ACTIVE_NOT_RECRUITING | NCT column |
| NCT05626114 | (GAlette) | RECRUITING | NCT column |
| NCT05878769 |  | ACTIVE_NOT_RECRUITING | NCT column |
| NCT05968326 | IMCODE003 | ACTIVE_NOT_RECRUITING | NCT column |
| NCT06603246 |  | TERMINATED | NCT column |
| NCT06619587 |  | RECRUITING | NCT column |
| NCT07137598 |  | RECRUITING | NCT column |
| NCT07169578 | TRONTIER 1 | ACTIVE_NOT_RECRUITING | NCT column |
| NCT07170150 | TRONTIER 2 | ACTIVE_NOT_RECRUITING | NCT column |
| NCT07174310 | PARAISO | RECRUITING | Study ID BN44715 |
| NCT07177352 | TRAVELLER | RECRUITING | Study ID WP45722 |
| NCT07351045 | Enith1 | ACTIVE_NOT_RECRUITING | NCT column |
| NCT07413939 | BREnnA | RECRUITING | NCT column |
| NCT07541079 | (novERA) | RECRUITING | NCT column |
| NCT07781657 | TARBELA-AD | RECRUITING | NCT column |
| NCT07783009 | (divarasib EAP) | AVAILABLE | Study ID AL46650 |
| NCT07827573 | kalitERA | RECRUITING | NCT column |
| NCT07843498 | ZUPREME-3 | RECRUITING | NCT column |
| NCT07889648 | ENI-SPIRE-2 | NOT_YET_RECRUITING | Study ID WC45975 |

Acronyms in parentheses come from the benchmark answers, not the JSON `acronym` field.

Study ID matching: rows whose NCT cell is `Not Specified` were matched on the `Study ID` column
against each study's `orgStudyIdInfo.id`, `acronym`, and `secondaryIdInfos`. Every match was unique.

### Deliberately excluded

| ID | Why |
| --- | --- |
| NCT05536349 | Not in the JSON, and should not be: its gold answer is "outside the scope of our indexed Roche/Genentech studies". Adding it would break that abstention question. |
| 2 `Not Applicable` rows (Venclexta insurance, Xolair in a child) | No study by design; abstention questions. |

### Distractor studies (added for realism): 300, rebuilt 2026-12-01 with the per-study rule

Rule (replaces the first rule; see Finding 7): a distractor is a look-alike of one core study. It
shares at least one condition MeSH term **or** one intervention MeSH term with that core study.
NCT06619587 has no MeSH terms, so it is matched on its free-text condition (`solid tumor`)
instead. Each core study ranks its look-alikes by the number of shared terms, ties broken by NCT
ID. Core studies then take turns in NCT order, each taking its best look-alike not already taken,
until 300 are chosen. A core study that runs out of look-alikes leaves its turns to the others.

Result: every core study has 11 to 13 look-alikes. NCT06603246 (COPD) has 11, because it shares its
small pool with NCT05878769. Morpheus-panBC took the spare slot, so it has 13. 288 were matched on
MeSH terms (`selected_by = mesh_overlap`) and 12 on free-text conditions
(`condition_text_overlap`). `overlap_terms` now lists only the terms shared with
`matched_core_study`. Full list: `roche_ctgov/selection.csv`.

Spot check: TRONTIER 1's look-alikes are Alzheimer's studies (BioFINDER-Brown, anti-amyloid
antibody trials, amyloid PET tracer studies). The corpus has 38 Alzheimer's distractors, up from
none. The obesity pool is small, so some of Enith1's look-alikes are loosely related (for example,
liver surgery grouped by BMI class).

## Build

```bash
# Others (JSON only, reads selection.csv):
uv run python -m roche_ctgov.build_corpus
# Re-pick the studies (needs the benchmark CSV, rewrites selection.csv):
uv run python -m roche_ctgov.build_corpus \
  --benchmark "v2_TISL Advanced RAG - 50-Question Evaluation Benchmark - v2 with answers.csv"
```

| Run | Result |
| --- | --- |
| 2026-12-01 | Exit 0 in 15 s. 25 core + 300 distractors = 325 files in `roche_ctgov/markdown/`, 15 MB. Completeness check passed on all 325 (every JSON value appears in its file). NCT05536349 reported missing from the JSON, as expected. |
| 2026-12-01 (JSON only) | `uv run python -m roche_ctgov.build_corpus` with no CSV present: exit 0, the same 325 files, byte-identical to the benchmark build. |
| 2026-12-01 (new distractor rule) | Exit 0. 325 files, 14 MB, completeness check passed. 11 to 13 distractors per core study (see Distractor studies). |
| 2026-12-01 (after review fixes) | Same 325 studies, exit 0, completeness passed. The renderer also passes the completeness check on all 5,718 studies in the JSON, not just the 325 selected. The build now reports Study IDs it could not match: `External` (the out-of-scope NCT05536349 row) and `lidERA` (an acronym not in the JSON; that study is already core via its NCT ID, NCT04961996). |

Largest files: NCT03337698 (450 KB), NCT02611323 (429 KB), NCT02291289 (367 KB), all studies with
posted results and large adverse-event tables (Finding 6). Smallest: about 5 KB.

Fields rendered under "Other fields" (no dedicated section): `derivedSection.miscInfoModule` (all
325 files), `documentSection.largeDocumentModule` (52 files: links to protocol / SAP / consent
PDFs), `annotationSection.annotationModule` (3 files).

Overview and usage: `roche_ctgov/README.md`. Code: `roche_ctgov/select_studies.py` (which studies), `roche_ctgov/render.py` (study to Markdown,
completeness check), `roche_ctgov/build_corpus.py` (CLI). Tests: `roche_ctgov/tests/` (47).

## Findings

1. **Gold answers disagree with the JSON's recruitment status in places.** The JSON snapshot is
   2026-11-30. Examples: TRONTIER 1 (NCT07169578) answer says "currently recruiting", JSON says
   ACTIVE_NOT_RECRUITING; Enith1 (NCT07351045) answer says "currently recruiting", JSON says
   ACTIVE_NOT_RECRUITING; kalitERA (NCT07827573) answer says "Not yet recruiting", JSON says
   RECRUITING. A RAG system that reads the corpus correctly will be scored wrong on these. Needs a
   full pass over all 50 answers before the benchmark is used. (Open)
2. **Several gold answers hedge with "typically" / "generally" / "e.g."** (washout periods, HbA1c
   caps, visual acuity). Check each against the study's eligibility text once the Markdown exists.
   (Open)
3. 13 of 50 rows have no NCT ID; 11 of those name a study in `Study ID` (6 distinct studies, added
   to core). Without them those questions would have no source document.
4. With only the 25 core studies, retrieval is nearly trivial; distractors are needed for the
   benchmark to test retrieval, not just answering.
5. **Contact details are in the JSON, and are kept for now.** Names, emails, and phone numbers sit
   in `contactsLocationsModule.centralContacts`, `locations[].contacts`, `overallOfficials`
   (investigator names), and `resultsSection.moreInfoModule.pointOfContact`. Two studies also carry
   an email address inside free text (summary, description, or eligibility). Site coordinates and
   ZIP codes are in `locations[]`. All of it goes into the Markdown. If it is removed later, the
   build should skip those fields (an allowlist), and mask email/phone patterns in free text with
   each masking logged here. (Deferred)
6. **Adverse-event tables can be very large, and are kept in full for now.** Across the 1,983
   studies with results: serious-event rows median 14, 90th percentile 123, max 1,267; other-event
   rows median 25, 90th percentile 109, max 914; arms per table median 2, max 29. A single file can
   be dominated by these tables, which may hurt retrieval. Only one core study (STARSCAPE) has
   posted results, and no benchmark question asks about adverse events, so the effect falls mainly
   on distractors. A future cap could rank events by the highest `numAffected / numAtRisk` in any
   arm and keep the top N, with a line naming how many were left out and keeping the event-group
   totals. (Deferred)

7. **Newer studies have no intervention MeSH terms, so the distractor rule finds nothing like
   them.** In the JSON, 12 of the 25 core studies have no intervention MeSH terms, including
   every Alzheimer's (TRONTIER 1 and 2, TRAVELLER, TARBELA-AD), obesity (Enith1, ZUPREME-3),
   Parkinson's (PARAISO), and rheumatoid-arthritis study; NCT06619587, Pagoda, Belvedere, and
   BREnnA also lack condition MeSH terms. Under the agreed rule (shared condition AND
   intervention term), 16 core studies get no distractors and 187 of 300 go to breast cancer.
   The corpus therefore does not test near-miss retrieval for the neuroscience, metabolic, and
   ophthalmology questions. (Resolved 2026-12-01: replaced by the per-study rule; see Distractor studies.)

## Decisions

| Date | Decision |
| --- | --- |
| 2026-12-01 | One Markdown file per study, built from the JSON. |
| 2026-12-01 | Core set = NCT column + Study ID matches (25 studies). |
| 2026-12-01 | Add distractor studies; record them separately from the core set. |
| 2026-12-01 | Raw JSON and CSV are git-ignored. |
| 2026-12-01 | Moved to tangj76/advanced-RAG, branch `roche-ctgov-corpus`, `roche_ctgov/` at the repo root. `--studies` defaults to the Scrape project's export. |
| 2026-12-01 | Distractor rule changed to per-core-study look-alikes: a shared condition OR intervention MeSH term (free-text conditions when a core study has no MeSH terms), taken in turns across core studies, about 12 each (Finding 7). |
| 2026-12-01 | The selection is committed as `roche_ctgov/selection.csv` (study IDs, roles, reasons; no questions or answers), replacing the git-ignored `manifest.csv`. Without `--benchmark` the build converts the studies in it, so other developers need only the JSON. Checked: a JSON-only build is byte-identical to a build with the benchmark. |
| 2026-12-01 | Restored root `pyproject.toml` and `uv.lock` (deleted in commit 6adfc16), taken from upstream VectorInstitute/advanced-RAG `ebff9c3`; `uv lock --check` passes. |
| 2026-12-01 | Conversion by a deterministic Python template (no LLM). |
| 2026-12-01 | Distractors: 300 similar studies (shared condition + intervention MeSH). |
| 2026-12-01 | Keep every JSON field in every file: nothing dropped, truncated, or masked. Trimming deferred (Findings 5, 6). |
| 2026-12-01 | Plan written: `docs/superpowers/plans/2026-12-01-roche-ctgov-markdown.md`. Build runs a completeness check on every file. |
| 2026-12-01 | First build: 325 files, completeness check passed (see Build). |
| 2026-12-01 | Design written: `docs/superpowers/specs/2026-12-01-roche-ctgov-markdown-design.md`. |
