"""Build the Roche ClinicalTrials.gov Markdown corpus.

Writes one Markdown file per selected study to ``<out>/markdown/``. Every file is
checked to hold every value of its study's JSON; the build fails if one does not.

Which studies are converted is recorded in ``<out>/selection.csv``, which is
committed. Run from the repository root:

- Without ``--benchmark`` (the usual case), the build reads ``selection.csv`` and
  converts those studies. Only the JSON export is needed::

      uv run python -m roche_ctgov.build_corpus

- With ``--benchmark``, the build picks the studies again from the benchmark CSV
  and rewrites ``selection.csv``.

``--studies`` defaults to the export written by ``ClinicalTrials.gov Scrape``.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

from roche_ctgov.render import missing_values, render_study
from roche_ctgov.select_studies import (
    load_benchmark_ids,
    nct_id,
    resolve_core,
    select_distractors,
)


# The ClinicalTrials.gov Scrape project's export, relative to the repo root.
DEFAULT_STUDIES = Path("ClinicalTrials.gov Scrape/outputs/scrape/roche_studies.json")
SELECTION_FILE = "selection.csv"
SELECTION_COLUMNS = [
    "nct_id",
    "role",
    "selected_by",
    "acronym",
    "status",
    "matched_core_study",
    "overlap_terms",
]


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--studies",
        type=Path,
        default=DEFAULT_STUDIES,
        help="ClinicalTrials.gov v2 JSON export (a list)",
    )
    parser.add_argument(
        "--benchmark",
        type=Path,
        default=None,
        help="TISL benchmark CSV; pick the studies again and rewrite selection.csv",
    )
    parser.add_argument("--out", type=Path, default=Path("roche_ctgov"), help="output directory")
    parser.add_argument("--distractors", type=int, default=300, help="number of distractor studies")
    return parser.parse_args(argv)


def _selection_row(
    study: dict,
    role: str,
    selected_by: str,
    matched: str = "",
    terms: tuple[str, ...] = (),
) -> dict:
    protocol = study["protocolSection"]
    return {
        "nct_id": nct_id(study),
        "role": role,
        "selected_by": selected_by,
        "acronym": protocol["identificationModule"].get("acronym", ""),
        "status": protocol.get("statusModule", {}).get("overallStatus", ""),
        "matched_core_study": matched,
        "overlap_terms": "; ".join(terms),
    }


def _select_from_benchmark(args: argparse.Namespace, studies_by_nct: dict[str, dict]) -> list[dict]:
    """Pick the studies from the benchmark, write selection.csv, and return its rows."""
    nct_ids, study_ids = load_benchmark_ids(args.benchmark)
    core = resolve_core(studies_by_nct, nct_ids, study_ids)
    distractors = select_distractors(studies_by_nct, set(core.core), n=args.distractors)

    rows = [_selection_row(studies_by_nct[n], "core", how) for n, how in core.core.items()]
    rows += [
        _selection_row(
            studies_by_nct[d.nct_id],
            "distractor",
            d.selected_by,
            d.matched_core_study,
            d.overlap_terms,
        )
        for d in distractors
    ]
    for missing in core.missing:
        print(f"missing from JSON: {missing}")
    for study_id in core.unmatched_study_ids:
        print(f"unmatched Study ID: {study_id}")
    if len(distractors) < args.distractors:
        print(f"WARNING: only {len(distractors)} distractor candidates, fewer than {args.distractors} requested")

    with (args.out / SELECTION_FILE).open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=SELECTION_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"selection written to {args.out / SELECTION_FILE}")
    return rows


def _read_selection(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def main(argv: list[str] | None = None) -> int:
    """Run the build.

    Returns 0 on success; 1 if a selected study is missing from the JSON or a file
    is missing a value; 2 if there is neither a benchmark CSV nor a selection file.
    """
    args = _parse_args(argv)
    selection_path = args.out / SELECTION_FILE
    if args.benchmark is None and not selection_path.exists():
        print(
            f"error: {selection_path} not found. Pass --benchmark <CSV> to pick the studies and write it.",
            file=sys.stderr,
        )
        return 2

    studies = json.loads(args.studies.read_text(encoding="utf-8"))
    studies_by_nct = {nct_id(s): s for s in studies}
    args.out.mkdir(parents=True, exist_ok=True)

    if args.benchmark is not None:
        rows = _select_from_benchmark(args, studies_by_nct)
        absent: list[str] = []
    else:
        selected = _read_selection(selection_path)
        rows = [r for r in selected if r["nct_id"] in studies_by_nct]
        absent = [r["nct_id"] for r in selected if r["nct_id"] not in studies_by_nct]
        print(f"selection read from {selection_path}")

    markdown_dir = args.out / "markdown"
    markdown_dir.mkdir(parents=True, exist_ok=True)
    for stale in markdown_dir.glob("*.md"):
        stale.unlink()

    problems: list[tuple[str, str, str]] = []
    for row in rows:
        study = studies_by_nct[row["nct_id"]]
        markdown = render_study(study)
        (markdown_dir / f"{row['nct_id']}.md").write_text(markdown, encoding="utf-8", newline="\n")
        problems += [(row["nct_id"], path, value) for path, value in missing_values(study, markdown)]

    roles = Counter(r["role"] for r in rows)
    print(f"core {roles['core']}")
    print(f"distractors {roles['distractor']}")
    print(f"files {len(rows)} -> {markdown_dir}")
    print("distractors per core study:")
    for core_nct, count in sorted(Counter(r["matched_core_study"] for r in rows if r["role"] == "distractor").items()):
        print(f"  {core_nct}: {count}")

    status = 0
    if absent:
        print(f"FAILED: {len(absent)} selected studies are not in {args.studies}: {', '.join(absent)}")
        status = 1
    if problems:
        print(f"FAILED: {len(problems)} values missing from the Markdown:")
        for nct, path, value in problems:
            print(f"  {nct} {path} = {value[:80]!r}")
        return 1
    print("completeness check: every JSON value appears in its file")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
