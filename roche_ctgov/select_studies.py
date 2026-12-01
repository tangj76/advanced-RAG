"""Choose which studies go into the corpus.

The core set is every study the TISL benchmark asks about: the NCT IDs in its
``ClinicalTrials.gov ID`` column, plus studies named only by protocol number in
its ``Study ID`` column. Distractors are look-alikes of individual core studies:
studies sharing a condition or intervention MeSH term with one core study (or,
for a core study with no MeSH terms, a free-text condition), taken in turn
across the core studies so every core study gets its own share.
"""

from __future__ import annotations

import csv
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path


NCT_COLUMN = "ClinicalTrials.gov ID"
STUDY_ID_COLUMN = "Study ID"
NCT_PATTERN = re.compile(r"NCT\d{8}")
_PLACEHOLDER_WORDS = {"NOT", "SPECIFIED", "APPLICABLE"}


@dataclass(frozen=True)
class CoreSelection:
    """The benchmark's studies found in the JSON, and the ones that were not."""

    core: dict[str, str]
    missing: list[str]
    unmatched_study_ids: list[str]


@dataclass(frozen=True)
class Distractor:
    """A non-core study chosen because it resembles a core study."""

    nct_id: str
    matched_core_study: str
    overlap_terms: tuple[str, ...]
    selected_by: str = "mesh_overlap"


def nct_id(study: dict) -> str:
    """Return a study's NCT ID."""
    return str(study["protocolSection"]["identificationModule"]["nctId"])


def load_benchmark_ids(csv_path: Path) -> tuple[set[str], set[str]]:
    """Read the NCT IDs and protocol study IDs the benchmark refers to.

    Returns
    -------
    tuple[set[str], set[str]]
        ``(nct_ids, study_ids)``. Placeholder cells such as ``Not Specified``
        contribute nothing, and NCT IDs written in the Study ID column are left
        to the NCT column.
    """
    nct_ids: set[str] = set()
    study_ids: set[str] = set()
    with csv_path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            nct_ids.update(NCT_PATTERN.findall(row.get(NCT_COLUMN) or ""))
            for raw in re.split(r"[,/;\s]+", row.get(STUDY_ID_COLUMN) or ""):
                token = raw.strip("()[]")
                if token and not NCT_PATTERN.fullmatch(token) and token.upper() not in _PLACEHOLDER_WORDS:
                    study_ids.add(token)
    return nct_ids, study_ids


def index_by_study_id(studies: list[dict]) -> dict[str, set[str]]:
    """Map each upper-cased org study ID, acronym, and secondary ID to NCT IDs."""
    index: dict[str, set[str]] = defaultdict(set)
    for study in studies:
        ident = study["protocolSection"]["identificationModule"]
        keys = [ident.get("orgStudyIdInfo", {}).get("id", ""), ident.get("acronym", "")]
        keys += [info.get("id", "") for info in ident.get("secondaryIdInfos", [])]
        for key in keys:
            if key:
                index[key.strip().upper()].add(nct_id(study))
    return dict(index)


def resolve_core(studies_by_nct: dict[str, dict], nct_ids: set[str], study_ids: set[str]) -> CoreSelection:
    """Find the benchmark's studies in the JSON.

    Raises
    ------
    ValueError
        If one Study ID matches more than one study.
    """
    core = {nct: "nct_column" for nct in sorted(nct_ids) if nct in studies_by_nct}
    missing = sorted(nct for nct in nct_ids if nct not in studies_by_nct)
    index = index_by_study_id(list(studies_by_nct.values()))
    unmatched: list[str] = []
    for study_id in sorted(study_ids):
        matches = sorted(index.get(study_id.upper(), set()))
        if not matches:
            unmatched.append(study_id)
        if len(matches) > 1:
            raise ValueError(f"Study ID {study_id!r} matches several studies: {', '.join(matches)}")
        if matches and matches[0] not in core:
            core[matches[0]] = f"study_id:{study_id}"
    return CoreSelection(core=dict(sorted(core.items())), missing=missing, unmatched_study_ids=unmatched)


def _mesh(study: dict, module: str) -> set[str]:
    return {m["term"] for m in study.get("derivedSection", {}).get(module, {}).get("meshes", [])}


def condition_mesh(study: dict) -> set[str]:
    """Return the study's condition MeSH terms."""
    return _mesh(study, "conditionBrowseModule")


def intervention_mesh(study: dict) -> set[str]:
    """Return the study's intervention MeSH terms."""
    return _mesh(study, "interventionBrowseModule")


def condition_text(study: dict) -> set[str]:
    """Return the study's free-text conditions, lower-cased."""
    conditions = study["protocolSection"].get("conditionsModule", {}).get("conditions", [])
    return {c.strip().lower() for c in conditions if c.strip()}


def _ranked_lookalikes(studies_by_nct: dict[str, dict], core: str, core_ncts: set[str]) -> list[Distractor]:
    """Rank non-core studies resembling ``core``, most overlap first, then NCT ID."""
    core_cond, core_int = condition_mesh(studies_by_nct[core]), intervention_mesh(studies_by_nct[core])
    core_text = condition_text(studies_by_nct[core])
    scored: list[tuple[int, Distractor]] = []
    for nct in sorted(studies_by_nct):
        if nct in core_ncts:
            continue
        study = studies_by_nct[nct]
        if core_cond or core_int:
            shared_cond, shared_int = condition_mesh(study) & core_cond, intervention_mesh(study) & core_int
            shared, how = shared_cond | shared_int, "mesh_overlap"
            score = len(shared_cond) + len(shared_int)
        else:
            shared, how = condition_text(study) & core_text, "condition_text_overlap"
            score = len(shared)
        if shared:
            scored.append((score, Distractor(nct, core, tuple(sorted(shared)), how)))
    scored.sort(key=lambda item: (-item[0], item[1].nct_id))
    return [d for _, d in scored]


def select_distractors(studies_by_nct: dict[str, dict], core_ncts: set[str], n: int = 300) -> list[Distractor]:
    """Pick up to ``n`` look-alikes of the core studies, in selection order.

    A study resembles a core study when it shares a condition or an intervention
    MeSH term with it. A core study with no MeSH terms is matched on its
    free-text conditions instead. Core studies take turns in NCT order, each
    taking its best-ranked look-alike not already taken, so every core study gets
    an equal share; when one runs out of look-alikes, the others keep taking
    turns until ``n`` are chosen or every list is used up.
    """
    ordered_core = sorted(core_ncts)
    ranked = {core: _ranked_lookalikes(studies_by_nct, core, core_ncts) for core in ordered_core}
    position = dict.fromkeys(ordered_core, 0)
    taken: set[str] = set()
    selected: list[Distractor] = []
    while len(selected) < n:
        progressed = False
        for core in ordered_core:
            candidates = ranked[core]
            while position[core] < len(candidates) and candidates[position[core]].nct_id in taken:
                position[core] += 1
            if position[core] < len(candidates) and len(selected) < n:
                choice = candidates[position[core]]
                selected.append(choice)
                taken.add(choice.nct_id)
                position[core] += 1
                progressed = True
        if not progressed:
            break
    return selected
