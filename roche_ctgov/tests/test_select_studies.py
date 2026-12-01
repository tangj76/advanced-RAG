"""Tests for choosing the core and distractor studies."""

import csv
from pathlib import Path

import pytest

from roche_ctgov.select_studies import (
    Distractor,
    load_benchmark_ids,
    resolve_core,
    select_distractors,
)


NCT_COL = "ClinicalTrials.gov ID"
STUDY_COL = "Study ID"


def make_study(
    nct: str,
    *,
    org_id: str = "",
    acronym: str = "",
    secondary: tuple[str, ...] = (),
    conditions: tuple[str, ...] = (),
    interventions: tuple[str, ...] = (),
    condition_text: tuple[str, ...] = (),
) -> dict:
    ident: dict = {"nctId": nct, "briefTitle": f"Study {nct}"}
    if org_id:
        ident["orgStudyIdInfo"] = {"id": org_id}
    if acronym:
        ident["acronym"] = acronym
    if secondary:
        ident["secondaryIdInfos"] = [{"id": s} for s in secondary]
    protocol: dict = {"identificationModule": ident}
    if condition_text:
        protocol["conditionsModule"] = {"conditions": list(condition_text)}
    return {
        "protocolSection": protocol,
        "derivedSection": {
            "conditionBrowseModule": {"meshes": [{"id": "D", "term": t} for t in conditions]},
            "interventionBrowseModule": {"meshes": [{"id": "D", "term": t} for t in interventions]},
        },
    }


def by_nct(*studies: dict) -> dict[str, dict]:
    return {s["protocolSection"]["identificationModule"]["nctId"]: s for s in studies}


def write_csv(path: Path, rows: list[tuple[str, str]]) -> Path:
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["Category", STUDY_COL, NCT_COL])
        for study_id, nct in rows:
            writer.writerow(["c", study_id, nct])
    return path


def test_load_benchmark_ids_splits_multi_id_cells(tmp_path: Path) -> None:
    path = write_csv(
        tmp_path / "b.csv",
        [("", "NCT07169578, NCT07170150"), ("", "Not Specified"), ("", "NCT07351045")],
    )
    nct_ids, _ = load_benchmark_ids(path)
    assert nct_ids == {"NCT07169578", "NCT07170150", "NCT07351045"}


def test_load_benchmark_ids_splits_study_id_cells(tmp_path: Path) -> None:
    path = write_csv(
        tmp_path / "b.csv",
        [("WN45443 / NCT07169578", ""), ("BN44715", ""), ("Not Applicable", "")],
    )
    _, study_ids = load_benchmark_ids(path)
    assert study_ids == {"WN45443", "BN44715"}


def test_load_benchmark_ids_strips_brackets(tmp_path: Path) -> None:
    path = write_csv(tmp_path / "b.csv", [("BO46775 (GO42784 / lidERA)", "")])
    _, study_ids = load_benchmark_ids(path)
    assert study_ids == {"BO46775", "GO42784", "lidERA"}


def test_resolve_core_reports_unmatched_study_ids() -> None:
    studies = by_nct(make_study("NCT00000001", org_id="BN44715"))
    result = resolve_core(studies, set(), {"BN44715", "ZZ00000"})
    assert result.unmatched_study_ids == ["ZZ00000"]


def test_resolve_core_matches_by_study_id_and_reports_missing() -> None:
    studies = by_nct(make_study("NCT00000001"), make_study("NCT00000002", org_id="BN44715"))
    result = resolve_core(studies, {"NCT00000001", "NCT00000009"}, {"BN44715"})
    assert result.core == {
        "NCT00000001": "nct_column",
        "NCT00000002": "study_id:BN44715",
    }
    assert result.missing == ["NCT00000009"]


def test_resolve_core_matches_acronym_and_secondary_ids() -> None:
    studies = by_nct(
        make_study("NCT00000001", acronym="Paraiso"),
        make_study("NCT00000002", secondary=("2023-001-EU",)),
    )
    result = resolve_core(studies, set(), {"PARAISO", "2023-001-eu"})
    assert result.core == {
        "NCT00000001": "study_id:PARAISO",
        "NCT00000002": "study_id:2023-001-eu",
    }


def test_resolve_core_prefers_nct_column_when_found_both_ways() -> None:
    studies = by_nct(make_study("NCT00000001", org_id="BN44715"))
    result = resolve_core(studies, {"NCT00000001"}, {"BN44715"})
    assert result.core == {"NCT00000001": "nct_column"}


def test_resolve_core_rejects_ambiguous_study_id() -> None:
    studies = by_nct(make_study("NCT00000001", org_id="X1"), make_study("NCT00000002", org_id="X1"))
    with pytest.raises(ValueError, match=r"NCT00000001.*NCT00000002"):
        resolve_core(studies, set(), {"X1"})


def test_select_distractors_accepts_condition_or_intervention_overlap_with_a_core_study() -> None:
    studies = by_nct(
        make_study("NCT00000001", conditions=("Alzheimer Disease",), interventions=("Antibodies",)),
        make_study("NCT00000010", conditions=("Alzheimer Disease",), interventions=("Insulin",)),
        make_study("NCT00000011", conditions=("Asthma",), interventions=("Antibodies",)),
        make_study("NCT00000012", conditions=("Asthma",), interventions=("Insulin",)),
    )
    result = select_distractors(studies, {"NCT00000001"})
    assert result == [
        Distractor("NCT00000010", "NCT00000001", ("Alzheimer Disease",), "mesh_overlap"),
        Distractor("NCT00000011", "NCT00000001", ("Antibodies",), "mesh_overlap"),
    ]


def test_select_distractors_lists_terms_shared_with_the_matched_core_study_only() -> None:
    studies = by_nct(
        make_study("NCT00000001", conditions=("A",), interventions=("X",)),
        make_study("NCT00000002", conditions=("B",), interventions=("Y",)),
        make_study("NCT00000010", conditions=("A", "B"), interventions=("X",)),
    )
    [only] = select_distractors(studies, {"NCT00000001", "NCT00000002"})
    assert only.matched_core_study == "NCT00000001"
    assert only.overlap_terms == ("A", "X")


def test_select_distractors_gives_each_core_study_its_own_share() -> None:
    # Core A has a big pool, core B a pool of 2: with n=4 each gets 2, not 4 for A.
    studies = by_nct(
        make_study("NCT00000001", conditions=("A",)),
        make_study("NCT00000002", conditions=("B",)),
        *[make_study(f"NCT0000010{i}", conditions=("A",)) for i in range(6)],
        make_study("NCT00000200", conditions=("B",)),
        make_study("NCT00000201", conditions=("B",)),
    )
    result = select_distractors(studies, {"NCT00000001", "NCT00000002"}, n=4)
    assert [d.matched_core_study for d in result] == ["NCT00000001", "NCT00000002"] * 2


def test_select_distractors_does_not_pick_a_study_twice_when_core_studies_share_a_pool() -> None:
    studies = by_nct(
        make_study("NCT00000001", conditions=("Alzheimer Disease",)),
        make_study("NCT00000002", conditions=("Alzheimer Disease",)),
        *[make_study(f"NCT0000010{i}", conditions=("Alzheimer Disease",)) for i in range(4)],
    )
    result = select_distractors(studies, {"NCT00000001", "NCT00000002"}, n=4)
    assert sorted(d.nct_id for d in result) == [f"NCT0000010{i}" for i in range(4)]
    assert [d.matched_core_study for d in result] == ["NCT00000001", "NCT00000002"] * 2


def test_select_distractors_ranks_by_overlap_size() -> None:
    studies = by_nct(
        make_study("NCT00000001", conditions=("A",), interventions=("X", "Y")),
        make_study("NCT00000010", conditions=("A",)),
        make_study("NCT00000011", conditions=("A",), interventions=("X", "Y")),
    )
    assert [d.nct_id for d in select_distractors(studies, {"NCT00000001"})] == ["NCT00000011", "NCT00000010"]


def test_select_distractors_lets_other_core_studies_fill_the_quota_when_one_runs_out() -> None:
    studies = by_nct(
        make_study("NCT00000001", conditions=("A",)),
        make_study("NCT00000002", conditions=("B",)),
        *[make_study(f"NCT0000010{i}", conditions=("A",)) for i in range(5)],
        make_study("NCT00000200", conditions=("B",)),
    )
    result = select_distractors(studies, {"NCT00000001", "NCT00000002"}, n=4)
    assert [d.matched_core_study for d in result] == ["NCT00000001", "NCT00000002", "NCT00000001", "NCT00000001"]


def test_select_distractors_falls_back_to_condition_text_for_core_without_mesh_terms() -> None:
    studies = by_nct(
        make_study("NCT00000001", condition_text=("Solid Tumor",)),
        make_study("NCT00000010", condition_text=("solid tumor", "KRAS G12D")),
        make_study("NCT00000011", condition_text=("Asthma",)),
    )
    assert select_distractors(studies, {"NCT00000001"}) == [
        Distractor("NCT00000010", "NCT00000001", ("solid tumor",), "condition_text_overlap"),
    ]


def test_select_distractors_is_deterministic() -> None:
    studies = [
        make_study("NCT00000001", conditions=("A",), interventions=("X",)),
        make_study("NCT00000002", conditions=("A",), interventions=("X",)),
        *[make_study(f"NCT000001{i:02d}", conditions=("A",), interventions=("X",)) for i in range(10)],
    ]
    core = {"NCT00000001", "NCT00000002"}
    forward = select_distractors(by_nct(*studies), core, n=5)
    backward = select_distractors(by_nct(*reversed(studies)), core, n=5)
    assert forward == backward


def test_select_distractors_returns_all_when_pool_is_small() -> None:
    studies = by_nct(
        make_study("NCT00000001", conditions=("A",), interventions=("X",)),
        make_study("NCT00000010", conditions=("A",), interventions=("X",)),
        make_study("NCT00000011", conditions=("A",), interventions=("X",)),
    )
    assert len(select_distractors(studies, {"NCT00000001"}, n=300)) == 2
