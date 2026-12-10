# csv-to-markdown

Converts the study metadata CSV into one markdown file per study, ready for a RAG pipeline to chunk, embed and feed to an LLM.

## Requirements

- Python 3.12+
- [uv](https://docs.astral.sh/uv/)
- No third-party dependencies (standard library only)

## Run

From the project root:

```powershell
uv run python csv_to_markdown/converter.py "csv_to_markdown/Data Request - Study Metadata_2026-12-09-1315.csv"
```

Equivalent: `uv run python -m csv_to_markdown.converter <csv_path> [out_dir]`.

Arguments:

| Argument   | Description                                          |
|------------|------------------------------------------------------|
| `csv_path` | Input CSV file (required)                            |
| `out_dir`  | Output folder (optional, default `csv_to_markdown/markdown`) |

Output is one `<STUDY_NUMBER>.md` per row, e.g. `markdown/BN44715.md`. Rows without a `STUDY_NUMBER` are skipped.

## Output format

```markdown
---
study_number: BN44715
phase: Phase III
status: Active
therapeutic_area: NS - NEUROSCIENCE
---

# Study BN44715: <short title>

## Overview (Study BN44715)
- **Scientific title:** ...

## Products (Study BN44715)
- **Molecule names:** A, B, C

## Management and Design (Study BN44715)
- **Blinding:** Double Blind
```

## How the code works

Source: [converter.py](converter.py)

- `SECTIONS` maps each markdown section to the CSV columns it contains. Edit it to regroup or add columns.
- `row_to_markdown(row)` renders one study:
  - YAML front matter holds key fields for metadata filtering.
  - Each `##` section heading repeats the study number, so a chunk split on headings still says which study it belongs to.
  - Empty values are skipped, and pipe-separated multi-values (`A | B`) become `A, B`.
  - Columns not listed in `SECTIONS` go under "Additional Details", so no data is dropped.
- `convert(csv_path, out_dir)` reads the CSV (UTF-8, BOM tolerated), writes one file per row, and returns the count.
- `main()` is the command-line entry point.

## Chunking suggestion

Split on `##` headings (for example with LangChain's `MarkdownHeaderTextSplitter`) and attach the front matter as metadata on every chunk.
