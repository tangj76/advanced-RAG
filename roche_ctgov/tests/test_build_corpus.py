"""End-to-end tests for the corpus build CLI on a tiny JSON and CSV."""

import copy
import csv
import json
from pathlib import Path

import pytest

from roche_ctgov.build_corpus import DEFAULT_STUDIES, SELECTION_COLUMNS, main


FIXTURE = Path(__file__).parent / "fixtures" / "mini_study.json"


def variant(nct: str, conditions: list[str], interventions: list[str], org_id: str = "") -> dict:
    study = copy.deepcopy(json.loads(FIXTURE.read_text(encoding="utf-8")))
    ident = study["protocolSection"]["identificationModule"]
    ident["nctId"] = nct
    ident["orgStudyIdInfo"] = {"id": org_id or f"ORG-{nct}"}
    ident["acronym"] = f"ACR-{nct[-2:]}"
    study["derivedSection"]["conditionBrowseModule"] = {"meshes": [{"id": "D", "term": t} for t in conditions]}
    study["derivedSection"]["interventionBrowseModule"] = {"meshes": [{"id": "D", "term": t} for t in interventions]}
    return study


@pytest.fixture
def inputs(tmp_path: Path) -> tuple[Path, Path]:
    studies = [
        variant("NCT00000001", ["Alzheimer Disease"], ["Antibodies"]),
        variant("NCT00000002", ["Obesity"], ["Peptides"], org_id="WC45975"),
        variant("NCT00000010", ["Alzheimer Disease"], ["Antibodies"]),
        variant("NCT00000011", ["Obesity"], ["Peptides"]),
        variant("NCT00000012", ["Asthma"], ["Insulin"]),
    ]
    studies_path = tmp_path / "studies.json"
    studies_path.write_text(json.dumps(studies), encoding="utf-8")
    csv_path = tmp_path / "bench.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["Category", "Study ID", "ClinicalTrials.gov ID"])
        writer.writerow(["c", "", "NCT00000001, NCT00000099"])
        writer.writerow(["c", "WC45975", "Not Specified"])
    return studies_path, csv_path


def run(inputs: tuple[Path, Path], out: Path, *extra: str) -> int:
    studies_path, csv_path = inputs
    return main(
        [
            "--studies",
            str(studies_path),
            "--benchmark",
            str(csv_path),
            "--out",
            str(out),
            *extra,
        ]
    )


def read_selection(out: Path) -> list[dict]:
    with (out / "selection.csv").open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_build_with_benchmark_writes_selection_and_one_file_per_study(
    inputs: tuple[Path, Path], tmp_path: Path
) -> None:
    out = tmp_path / "out"
    assert run(inputs, out) == 0
    with (out / "selection.csv").open(encoding="utf-8", newline="") as f:
        assert next(csv.reader(f)) == SELECTION_COLUMNS
    rows = read_selection(out)
    assert [(r["nct_id"], r["role"], r["selected_by"]) for r in rows] == [
        ("NCT00000001", "core", "nct_column"),
        ("NCT00000002", "core", "study_id:WC45975"),
        ("NCT00000010", "distractor", "mesh_overlap"),
        ("NCT00000011", "distractor", "mesh_overlap"),
    ]
    assert rows[2]["matched_core_study"] == "NCT00000001"
    assert rows[2]["overlap_terms"] == "Alzheimer Disease; Antibodies"
    assert rows[0]["matched_core_study"] == ""
    assert sorted(p.stem for p in (out / "markdown").glob("*.md")) == [r["nct_id"] for r in rows]


def test_build_removes_stale_markdown(inputs: tuple[Path, Path], tmp_path: Path) -> None:
    out = tmp_path / "out"
    (out / "markdown").mkdir(parents=True)
    (out / "markdown" / "NCT99999999.md").write_text("stale", encoding="utf-8")
    assert run(inputs, out) == 0
    assert not (out / "markdown" / "NCT99999999.md").exists()


def test_build_reports_missing_benchmark_ids(
    inputs: tuple[Path, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(inputs, tmp_path / "out") == 0
    assert "NCT00000099" in capsys.readouterr().out


def test_build_reports_unmatched_study_ids(
    inputs: tuple[Path, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    studies_path, csv_path = inputs
    with csv_path.open("a", encoding="utf-8", newline="") as f:
        csv.writer(f).writerow(["c", "QQ99999", "Not Specified"])
    assert run(inputs, tmp_path / "out") == 0
    assert "unmatched Study ID: QQ99999" in capsys.readouterr().out


def test_build_warns_when_fewer_distractors_than_requested(
    inputs: tuple[Path, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(inputs, tmp_path / "out", "--distractors", "300") == 0
    assert "only 2 distractor candidates" in capsys.readouterr().out.lower()


def test_markdown_files_do_not_mention_roles(inputs: tuple[Path, Path], tmp_path: Path) -> None:
    out = tmp_path / "out"
    run(inputs, out)
    for path in (out / "markdown").glob("*.md"):
        text = path.read_text(encoding="utf-8").lower()
        assert "distractor" not in text
        assert "core study" not in text


def test_build_is_byte_identical_on_rerun(inputs: tuple[Path, Path], tmp_path: Path) -> None:
    out = tmp_path / "out"
    run(inputs, out)
    first = {p.name: p.read_bytes() for p in [*(out / "markdown").glob("*.md"), out / "selection.csv"]}
    run(inputs, out)
    second = {p.name: p.read_bytes() for p in [*(out / "markdown").glob("*.md"), out / "selection.csv"]}
    assert first == second


def test_studies_default_is_the_scraper_output() -> None:
    assert Path("ClinicalTrials.gov Scrape/outputs/scrape/roche_studies.json") == DEFAULT_STUDIES


def test_build_reads_default_studies_path_when_not_given(
    inputs: tuple[Path, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    studies_path, csv_path = inputs
    target = tmp_path / DEFAULT_STUDIES
    target.parent.mkdir(parents=True)
    target.write_bytes(studies_path.read_bytes())
    monkeypatch.chdir(tmp_path)
    assert main(["--benchmark", str(csv_path), "--out", str(tmp_path / "out")]) == 0


def test_build_without_benchmark_uses_the_committed_selection(inputs: tuple[Path, Path], tmp_path: Path) -> None:
    studies_path, _ = inputs
    out = tmp_path / "out"
    assert run(inputs, out) == 0
    selection_before = (out / "selection.csv").read_bytes()
    first = {p.name: p.read_bytes() for p in (out / "markdown").glob("*.md")}
    for path in (out / "markdown").glob("*.md"):
        path.unlink()

    assert main(["--studies", str(studies_path), "--out", str(out)]) == 0
    assert {p.name: p.read_bytes() for p in (out / "markdown").glob("*.md")} == first
    assert (out / "selection.csv").read_bytes() == selection_before


def test_build_without_benchmark_or_selection_explains_what_is_missing(
    inputs: tuple[Path, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    studies_path, _ = inputs
    assert main(["--studies", str(studies_path), "--out", str(tmp_path / "empty")]) == 2
    err = capsys.readouterr().err
    assert "selection.csv" in err
    assert "--benchmark" in err


def test_build_without_benchmark_reports_selected_studies_missing_from_json(
    inputs: tuple[Path, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    studies_path, _ = inputs
    out = tmp_path / "out"
    assert run(inputs, out) == 0
    studies = [
        s
        for s in json.loads(studies_path.read_text(encoding="utf-8"))
        if s["protocolSection"]["identificationModule"]["nctId"] != "NCT00000010"
    ]
    smaller = tmp_path / "smaller.json"
    smaller.write_text(json.dumps(studies), encoding="utf-8")
    capsys.readouterr()

    assert main(["--studies", str(smaller), "--out", str(out)]) == 1
    assert "NCT00000010" in capsys.readouterr().out
    assert not (out / "markdown" / "NCT00000010.md").exists()
    assert (out / "markdown" / "NCT00000001.md").exists()
