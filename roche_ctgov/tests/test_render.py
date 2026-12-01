"""Tests for rendering one study to Markdown and checking nothing was lost."""

import copy
import json
from pathlib import Path

import pytest

from roche_ctgov.render import format_value, leaf_values, missing_values, render_study


FIXTURE = Path(__file__).parent / "fixtures" / "mini_study.json"


@pytest.fixture
def study() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_format_value_maps_scalars() -> None:
    assert [format_value(v) for v in (True, False, None, 41, 25.77427, "x")] == [
        "Yes",
        "No",
        "",
        "41",
        "25.77427",
        "x",
    ]


def test_render_has_no_missing_values_for_fixture(study: dict) -> None:
    assert missing_values(study, render_study(study)) == []


def test_missing_values_detects_a_dropped_value(study: dict) -> None:
    markdown = render_study(study).replace("site@example.org", "")
    assert missing_values(study, markdown) == [
        (
            "protocolSection.contactsLocationsModule.locations[0].contacts[0].email",
            "site@example.org",
        ),
    ]


def test_leaf_values_skips_empty_values() -> None:
    assert leaf_values({"a": "", "b": [], "c": {"d": None, "e": 0}}) == [("c.e", "0")]


def test_title_uses_acronym_when_present(study: dict) -> None:
    assert render_study(study).splitlines()[0] == "# TESTER 1: A Study of Testumab in Early Example Disease"


def test_title_falls_back_to_brief_title(study: dict) -> None:
    del study["protocolSection"]["identificationModule"]["acronym"]
    assert render_study(study).splitlines()[0] == "# A Study of Testumab in Early Example Disease"


def test_table_cells_escape_pipes_and_newlines(study: dict) -> None:
    lines = render_study(study).splitlines()
    arm_line = next(line for line in lines if "Testumab 1.8 mg/kg IV" in line)
    if arm_line.startswith("|"):
        assert "<br>" in arm_line
        assert "\\|" in arm_line
    table_lines = [line for line in lines if line.startswith("|")]
    assert table_lines, "expected at least one table"
    block: list[str] = []
    for line in [*lines, ""]:
        if line.startswith("|"):
            block.append(line)
        elif block:
            widths = {len(row.replace("\\|", "").split("|")) for row in block}
            assert len(widths) == 1, block
            block = []


def test_unknown_fields_are_rendered(study: dict) -> None:
    markdown = render_study(study)
    for text in (
        "a value from a field added to the API later",
        "an unknown module value",
        "42",
    ):
        assert text in markdown
    assert "futureModule" in markdown


def test_all_adverse_events_are_rendered(study: dict) -> None:
    markdown = render_study(study)
    for term in (
        "ARIA-E",
        "Pneumonia",
        "Headache",
        "Infusion related reaction",
        "Fall",
    ):
        assert term in markdown


def test_adverse_event_columns_are_named_by_group(study: dict) -> None:
    markdown = render_study(study)
    assert "Testumab (EG000)" in markdown
    assert "Placebo (EG001)" in markdown


def test_contacts_and_coordinates_are_kept(study: dict) -> None:
    markdown = render_study(study)
    for text in (
        "global-roche-genentech-trials@gene.com",
        "site@example.org",
        "25.77427",
        "genentech@druginfo.com",
    ):
        assert text in markdown


def test_eligibility_criteria_are_verbatim(study: dict) -> None:
    criteria = study["protocolSection"]["eligibilityModule"]["eligibilityCriteria"]
    assert criteria in render_study(study)


def test_study_without_results_renders_without_results_section(study: dict) -> None:
    del study["resultsSection"]
    study["hasResults"] = False
    markdown = render_study(study)
    assert "## Results" not in markdown
    assert missing_values(study, markdown) == []


def test_render_is_deterministic(study: dict) -> None:
    assert render_study(copy.deepcopy(study)) == render_study(study)


def test_baseline_measure_with_only_a_title_keeps_its_title(study: dict) -> None:
    study["resultsSection"]["baselineCharacteristicsModule"]["measures"].append({"title": "Region of Enrollment"})
    assert "Region of Enrollment" in render_study(study)


def test_class_without_categories_keeps_its_title(study: dict) -> None:
    measure = study["resultsSection"]["baselineCharacteristicsModule"]["measures"][1]
    measure["classes"].append({"title": "Not Hispanic or Latino"})
    assert "Not Hispanic or Latino" in render_study(study)


def test_source_text_with_escaped_pipe_passes_completeness_in_a_table(
    study: dict,
) -> None:
    study["resultsSection"]["adverseEventsModule"]["otherEvents"][0]["term"] = "P(x\\>=8\\|n=9)"
    assert missing_values(study, render_study(study)) == []


def test_table_cell_with_pipe_and_newline_is_escaped(study: dict) -> None:
    study["protocolSection"]["contactsLocationsModule"]["locations"][1]["facility"] = "Clinique A | B\nBatiment 2"
    markdown = render_study(study)
    assert "Clinique A \\| B<br>Batiment 2" in markdown
    assert missing_values(study, markdown) == []
