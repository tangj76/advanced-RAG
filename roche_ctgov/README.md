# Roche ClinicalTrials.gov Markdown corpus

`roche_ctgov` turns the Roche ClinicalTrials.gov export into a folder of Markdown files, one per
study, for running the 50-question TISL benchmark through the repository's RAG notebooks.
Notebook 04 (`implementations/regulatory_policy_qa/04_bring_your_own_corpus.ipynb`) reads a folder
of `.md` files directly.

The corpus holds every study the benchmark asks about (the core set), plus similar Roche studies
as distractors, so a retriever has to find the right study rather than the only one. Each file
contains every field of its study's JSON. Nothing is dropped, truncated, or masked, and the build
fails if any value is missing from its file.

## Build the corpus (only the JSON is needed)

The studies to convert are listed in [`selection.csv`](selection.csv), which is committed. To build
the corpus you only need the study export, not the benchmark CSV.

1. Get the export. Either run the scraper:

   ```bash
   cd "ClinicalTrials.gov Scrape" && uv run python -m scripts.roche_studies_scraper && cd ..
   ```

   or copy an existing `roche_studies.json` to
   `ClinicalTrials.gov Scrape/outputs/scrape/roche_studies.json`. That folder is git-ignored.

2. From the repository root, after `uv sync --frozen --all-packages --all-extras --dev`:

   ```bash
   uv run python -m roche_ctgov.build_corpus
   ```

   If the JSON is somewhere else, add `--studies path/to/roche_studies.json`.

A run takes about 15 seconds and ends with a summary:

```text
selection read from roche_ctgov/selection.csv
core 25
distractors 300
files 325 -> roche_ctgov/markdown
distractors per core study:
  ...
completeness check: every JSON value appears in its file
```

| Exit status | Meaning |
| --- | --- |
| 0 | All files written, and every JSON value appears in its file. |
| 1 | A study in `selection.csv` is not in your JSON (the IDs are listed; the others are still written), or a file is missing a value (each `(NCT ID, JSON path, value)` is listed). |
| 2 | There is no `selection.csv` and no `--benchmark` was given. |

A JSON export from a different date can lack a selected study, or carry newer values. The build
converts whatever your JSON holds for each selected study.

## Change the selection (needs the benchmark CSV)

Only someone with the benchmark CSV can pick the studies again. This rewrites `selection.csv`;
commit the new file afterwards.

```bash
uv run python -m roche_ctgov.build_corpus \
  --benchmark "v2_TISL Advanced RAG - 50-Question Evaluation Benchmark - v2 with answers.csv"
```

The CSV needs the columns `Study ID` and `ClinicalTrials.gov ID`. It stays git-ignored at the
repository root. The run also prints `missing from JSON` (NCT IDs in the CSV that the export lacks)
and `unmatched Study ID` (Study IDs that match no study). These are reports, not errors, and each
one is explained in `CORPUS.md`.

| Option | Default | Meaning |
| --- | --- | --- |
| `--studies PATH` | `ClinicalTrials.gov Scrape/outputs/scrape/roche_studies.json` | The study JSON. |
| `--benchmark PATH` | none | Pick the studies again and rewrite `selection.csv`. |
| `--out DIR` | `roche_ctgov` | Where `selection.csv` is read from or written to, and where `markdown/` goes. |
| `--distractors N` | `300` | How many distractor studies to pick (with `--benchmark` only). |

## Outputs

- **`markdown/<NCT ID>.md`** (git-ignored; every build regenerates it): one file per study, in a
  single flat folder. The build deletes the old `.md` files first, so the folder always matches
  `selection.csv`. Nothing in a file or its path says whether it is a core study or a distractor.
  Each file contains these sections, in order, and leaves out any that are empty:
  1. Title and key facts
  2. Summary and detailed description
  3. Conditions and keywords
  4. Design
  5. MeSH terms
  6. Arms and interventions
  7. Outcomes
  8. Eligibility, with the criteria text verbatim
  9. Contacts and locations, with a table of every site
  10. References and IPD sharing
  11. Results, when posted: participant flow, baseline, outcome measures, and adverse events, as
      tables with one column per arm
  12. **Other fields**: anything the sections above don't cover, labelled with its JSON path
- **`selection.csv`** (committed; written only with `--benchmark`): one row per study, with these
  columns:
  - `nct_id`
  - `role`: `core` or `distractor`
  - `selected_by`: `nct_column`, `study_id:<ID>`, `mesh_overlap`, or `condition_text_overlap`
  - `acronym`
  - `status`
  - `matched_core_study`
  - `overlap_terms`: the terms shared with `matched_core_study`

  It holds study IDs only, with none of the benchmark's questions or answers.

## How studies are selected

- **Core:** every `NCT\d{8}` in the CSV's `ClinicalTrials.gov ID` column, plus every `Study ID`
  value that matches a study's org study ID, acronym, or secondary ID, ignoring case. A Study ID
  that matches more than one study stops the build.
- **Distractors:** look-alikes of each core study. A study qualifies for a core study if it shares
  at least one condition **or** one intervention MeSH term with it. A core study with no MeSH terms
  is matched on its free-text conditions instead. Each core study ranks its look-alikes by the
  number of shared terms, with ties broken by NCT ID. Core studies then take turns, each taking its
  best look-alike not already taken. With 300 distractors and 25 core studies, that is about 12
  each. The same inputs always give the same selection.

## Code

| File | What it does |
| --- | --- |
| `select_studies.py` | Reads the benchmark IDs and picks the core and distractor studies. |
| `render.py` | Renders one study dict as Markdown (`render_study`), and checks that every leaf value appears in it (`missing_values`). |
| `build_corpus.py` | The command line: reads `selection.csv` (or picks the studies with `--benchmark` and writes it), renders, checks, and writes the files. |
| `selection.csv` | The committed list of studies to convert. |
| `tests/` | Pytest tests, with a hand-made study in `tests/fixtures/mini_study.json`. |

Run the tests and lint with:

```bash
uv run pytest roche_ctgov/tests -q
uv run ruff check roche_ctgov && uv run ruff format --check roche_ctgov
```

## Known limitations

These are tracked in `CORPUS.md`:

- **Some look-alikes are loose.** Where the export has few similar studies (obesity, COPD), some
  look-alikes share only a broad term (Finding 7 and the Distractor studies section).
- **Gold answers can disagree with the export (Findings 1 and 2).** Some benchmark answers state a
  recruitment status that the 2026-11-30 export no longer shows.
- **Contact details and large tables are kept (Findings 5 and 6).** Names, emails, phone numbers,
  and site coordinates are kept. Adverse-event tables can have over a thousand rows. Trimming
  either is deferred.
