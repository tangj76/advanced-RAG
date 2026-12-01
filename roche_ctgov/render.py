"""Render one ClinicalTrials.gov v2 study as Markdown, keeping every field.

Readable sections come first. Every section renderer handles the keys it knows
and passes the rest of its module to the generic renderer, and a final "Other
fields" section renders every module no section claims, so a field the API adds
later still reaches the file. ``missing_values`` checks that promise.
"""

from __future__ import annotations

import re
from typing import Any


Scalar = str | int | float | bool | None

_LABELS = {
    "nctId": "NCT ID",
    "numAffected": "affected",
    "numAtRisk": "at risk",
    "numEvents": "events",
    "numSubjects": "participants",
    "numUnits": "units",
    "lowerLimit": "lower",
    "upperLimit": "upper",
}

# (module key, heading) for protocol modules rendered as plain field lists.
_SIMPLE_PROTOCOL_SECTIONS = [
    ("conditionsModule", "Conditions and keywords"),
    ("designModule", "Design"),
]
_KEY_FACT_MODULES = [
    ("identificationModule", "Identification"),
    ("statusModule", "Status"),
    ("sponsorCollaboratorsModule", "Sponsor and collaborators"),
    ("oversightModule", "Oversight"),
]


# --- values


def format_value(value: Scalar) -> str:
    """Format a scalar the way the Markdown shows it."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    return str(value)


def _is_empty(value: Any) -> bool:
    return value is None or value in ("", [], {})


def leaf_values(study: dict) -> list[tuple[str, str]]:
    """Return ``(json_path, formatted_value)`` for every non-empty scalar leaf."""
    leaves: list[tuple[str, str]] = []

    def walk(node: Any, path: str) -> None:
        if isinstance(node, dict):
            for key, child in node.items():
                walk(child, f"{path}.{key}" if path else key)
        elif isinstance(node, list):
            for i, child in enumerate(node):
                walk(child, f"{path}[{i}]")
        elif not _is_empty(node):
            leaves.append((path, format_value(node)))

    walk(study, "")
    return leaves


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("<br>", " ")).strip()


def missing_values(study: dict, markdown: str) -> list[tuple[str, str]]:
    """Return the leaves of ``study`` whose value does not appear in ``markdown``.

    A value counts as present written as-is (body text) or escaped the way table
    cells escape it (pipes backslash-escaped, newlines as ``<br>``).
    """
    haystack = _normalize(markdown)
    return [
        (path, value)
        for path, value in leaf_values(study)
        if _normalize(value) not in haystack and _normalize(value.replace("|", "\\|")) not in haystack
    ]


# --- primitives


def _label(key: str) -> str:
    if key in _LABELS:
        return _LABELS[key]
    words = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", key)
    return words[:1].upper() + words[1:].lower()


def _cell(value: Any) -> str:
    """Flatten any value into one table cell."""
    if isinstance(value, dict):
        text = "; ".join(f"{_label(k)}: {_cell(v)}" for k, v in value.items() if not _is_empty(v))
    elif isinstance(value, list):
        sep = " / " if any(isinstance(v, dict) for v in value) else ", "
        text = sep.join(_cell(v) for v in value if not _is_empty(v))
    else:
        text = format_value(value)
    return text.replace("|", "\\|").replace("\r\n", "\n").replace("\n", "<br>")


def _table(headers: list[str], rows: list[list[str]]) -> str:
    if not rows:
        return ""
    escaped = [h.replace("|", "\\|") for h in headers]
    lines = ["| " + " | ".join(escaped) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(lines) + "\n"


def _generic_table(items: list[dict]) -> str:
    """Build a table with one column per key the items use, in first-seen order."""
    columns: list[str] = []
    for item in items:
        columns += [k for k in item if k not in columns and not _is_empty(item[k])]
    rows = [[_cell(item.get(k)) for k in columns] for item in items]
    return _table([_label(k) for k in columns], rows)


def _fields(obj: dict, skip: frozenset[str] | set[str] = frozenset(), depth: int = 0) -> str:
    """Render a dict as a bullet list; lists of dicts become tables."""
    out: list[str] = []
    indent = "  " * depth
    for key, value in obj.items():
        if key in skip or _is_empty(value):
            continue
        label = _label(key)
        if isinstance(value, dict):
            out.append(f"{indent}- **{label}:**\n{_fields(value, depth=depth + 1)}")
        elif isinstance(value, list) and any(isinstance(v, dict) for v in value):
            dicts = [v for v in value if isinstance(v, dict)]
            others = [v for v in value if not isinstance(v, dict) and not _is_empty(v)]
            block = f"\n**{label}:**\n\n{_generic_table(dicts)}"
            if others:
                block += f"\n{_cell(others)}\n"
            out.append(block + "\n")
        elif isinstance(value, list):
            out.append(f"{indent}- **{label}:** {_cell(value)}\n")
        elif isinstance(value, str) and "\n" in value and depth == 0:
            out.append(f"\n**{label}:**\n\n{value.strip()}\n\n")
        else:
            out.append(f"{indent}- **{label}:** {_cell(value)}\n")
    return "".join(out)


def _section(heading: str, body: str, level: int = 2, *, keep_heading: bool = False) -> str:
    """Return a heading and body; an empty body drops both unless ``keep_heading``."""
    body = body.strip("\n")
    if not body:
        return f"{'#' * level} {heading}\n\n" if keep_heading else ""
    return f"{'#' * level} {heading}\n\n{body}\n\n"


# --- per-group tables


def _group_headers(groups: list[dict]) -> dict[str, str]:
    return {g["id"]: f"{g.get('title') or g['id']} ({g['id']})" for g in groups if "id" in g}


def _stat_text(stat: dict) -> str:
    parts = []
    for key, value in stat.items():
        if key == "groupId" or _is_empty(value):
            continue
        text = _cell(value)
        parts.append(text if key == "value" else f"{_label(key)} {text}")
    return "; ".join(parts)


def _pivot(rows: list[dict], per_group_key: str, headers: dict[str, str]) -> str:
    """Table with the rows' own fields as columns, then one column per group."""
    columns: list[str] = []
    for row in rows:
        columns += [k for k in row if k != per_group_key and k not in columns and not _is_empty(row[k])]
    group_ids = list(headers)
    for row in rows:
        for stat in row.get(per_group_key, []):
            gid = stat.get("groupId", "")
            if gid not in group_ids:
                group_ids.append(gid)
    table_rows = []
    for row in rows:
        by_group: dict[str, list[str]] = {}
        for stat in row.get(per_group_key, []):
            by_group.setdefault(stat.get("groupId", ""), []).append(_stat_text(stat))
        table_rows.append([_cell(row.get(k)) for k in columns] + [" / ".join(by_group.get(g, [])) for g in group_ids])
    titles = [headers.get(g, g or "No group") for g in group_ids]
    return _table([_label(k) for k in columns] + titles, table_rows)


def _denoms(denoms: list[dict], headers: dict[str, str], label: str = "Denominators") -> str:
    return f"**{label}:**\n\n{_pivot(denoms, 'counts', headers)}\n" if denoms else ""


def _classes(classes: list[dict], headers: dict[str, str]) -> str:
    out: list[str] = []
    rows: list[dict] = []
    for cls in classes:
        if not cls.get("categories") and cls.get("title"):
            rows.append({"class": cls["title"]})
        for cat in cls.get("categories", []):
            row = {"class": cls.get("title", ""), "category": cat.get("title", "")}
            row.update({k: v for k, v in cat.items() if k != "title"})
            rows.append(row)
    out.append(_pivot(rows, "measurements", headers))
    for cls in classes:
        name = cls.get("title") or "all participants"
        if cls.get("denoms"):
            out.append("\n" + _denoms(cls["denoms"], headers, f"Denominators for {name}"))
        extra = _fields(cls, skip={"title", "categories", "denoms"})
        if extra:
            out.append(f"\n**Other fields for {name}:**\n\n{extra}")
    return "".join(out)


# --- protocol sections


def _title(ident: dict) -> str:
    brief = ident.get("briefTitle") or ident.get("officialTitle") or ident.get("nctId", "")
    acronym = ident.get("acronym")
    return f"# {acronym}: {brief}\n\n" if acronym else f"# {brief}\n\n"


def _description(module: dict) -> str:
    out = []
    if module.get("briefSummary"):
        out.append(_section("Summary", module["briefSummary"]))
    if module.get("detailedDescription"):
        out.append(_section("Detailed description", module["detailedDescription"]))
    rest = _fields(module, skip={"briefSummary", "detailedDescription"})
    if rest:
        out.append(_section("Other description fields", rest))
    return "".join(out)


def _arms(module: dict) -> str:
    out = []
    for arm in module.get("armGroups", []):
        out.append(_section(f"Arm: {arm.get('label', '')}", _fields(arm), level=3))
    for item in module.get("interventions", []):
        heading = f"Intervention: {item.get('name', '')}"
        out.append(_section(heading, _fields(item), level=3))
    out.append(_fields(module, skip={"armGroups", "interventions"}))
    return _section("Arms and interventions", "".join(out))


def _outcomes(module: dict) -> str:
    out = []
    for key, value in module.items():
        if _is_empty(value):
            continue
        if isinstance(value, list) and all(isinstance(v, dict) for v in value):
            items = []
            for item in value:
                items.append(_section(item.get("measure", "Outcome"), _fields(item), level=4))
            out.append(_section(_label(key), "".join(items), level=3))
        else:
            out.append(_fields({key: value}))
    return _section("Outcomes", "".join(out))


def _eligibility(module: dict) -> str:
    body = _fields(module, skip={"eligibilityCriteria"})
    if module.get("eligibilityCriteria"):
        body += f"\n**Criteria:**\n\n{module['eligibilityCriteria'].strip()}\n"
    return _section("Eligibility", body)


def _locations(module: dict) -> str:
    out = []
    for key in ("centralContacts", "overallOfficials"):
        if module.get(key):
            out.append(_section(_label(key), _generic_table(module[key]), level=3))
    sites = module.get("locations", [])
    if sites:
        countries: dict[str, int] = {}
        for site in sites:
            countries[site.get("country", "Unknown")] = countries.get(site.get("country", "Unknown"), 0) + 1
        summary = f"{len(sites)} sites in {len(countries)} countries: " + ", ".join(
            f"{country} ({count})" for country, count in sorted(countries.items(), key=lambda kv: (-kv[1], kv[0]))
        )
        out.append(_section("Locations", f"{summary}\n\n{_generic_table(sites)}", level=3))
    out.append(_fields(module, skip={"centralContacts", "overallOfficials", "locations"}))
    return _section("Contacts and locations", "".join(out))


# --- results sections


def _participant_flow(module: dict) -> str:
    headers = _group_headers(module.get("groups", []))
    out = [_fields(module, skip={"groups", "periods"})]
    if module.get("groups"):
        out.append(f"\n**Groups:**\n\n{_generic_table(module['groups'])}\n")
    for period in module.get("periods", []):
        body = []
        if period.get("milestones"):
            body.append(f"**Milestones:**\n\n{_pivot(period['milestones'], 'achievements', headers)}\n")
        if period.get("dropWithdraws"):
            body.append(f"**Dropouts and withdrawals:**\n\n{_pivot(period['dropWithdraws'], 'reasons', headers)}\n")
        body.append(_fields(period, skip={"title", "milestones", "dropWithdraws"}))
        out.append(_section(f"Period: {period.get('title') or 'untitled'}", "".join(body), level=4))
    return _section("Participant flow", "".join(out), level=3)


def _measure(measure: dict, headers: dict[str, str], level: int) -> str:
    body = [_fields(measure, skip={"title", "groups", "denoms", "classes", "analyses"})]
    if measure.get("groups"):
        body.append(f"\n**Groups:**\n\n{_generic_table(measure['groups'])}\n")
    body.append("\n" + _denoms(measure.get("denoms", []), headers))
    if measure.get("classes"):
        body.append(f"\n**Results:**\n\n{_classes(measure['classes'], headers)}\n")
    for i, analysis in enumerate(measure.get("analyses", []), start=1):
        body.append(f"\n**Statistical analysis {i}:**\n\n{_fields(analysis)}")
    heading = measure.get("title") or "Measure"
    return _section(heading, "".join(body), level=level, keep_heading=bool(measure.get("title")))


def _baseline(module: dict) -> str:
    headers = _group_headers(module.get("groups", []))
    out = [_fields(module, skip={"groups", "denoms", "measures"})]
    if module.get("groups"):
        out.append(f"\n**Groups:**\n\n{_generic_table(module['groups'])}\n")
    out.append("\n" + _denoms(module.get("denoms", []), headers))
    out += [_measure(m, headers, level=4) for m in module.get("measures", [])]
    return _section("Baseline characteristics", "".join(out), level=3)


def _outcome_measures(module: dict) -> str:
    out = [_fields(module, skip={"outcomeMeasures"})]
    for measure in module.get("outcomeMeasures", []):
        headers = _group_headers(measure.get("groups", []))
        prefix = f"{_label(measure['type'])} outcome: " if measure.get("type") else ""
        out.append(
            _measure(
                {**measure, "title": prefix + (measure.get("title") or "")},
                headers,
                level=4,
            )
        )
    return _section("Outcome measures", "".join(out), level=3)


def _adverse_events(module: dict) -> str:
    headers = _group_headers(module.get("eventGroups", []))
    out = [_fields(module, skip={"eventGroups", "seriousEvents", "otherEvents"})]
    if module.get("eventGroups"):
        out.append(f"\n**Event groups (totals per arm):**\n\n{_generic_table(module['eventGroups'])}\n")
    for key, heading in (
        ("seriousEvents", "Serious adverse events"),
        ("otherEvents", "Other adverse events"),
    ):
        events = module.get(key, [])
        if events:
            out.append(
                _section(
                    f"{heading} ({len(events)})",
                    _pivot(events, "stats", headers),
                    level=4,
                )
            )
    return _section("Adverse events", "".join(out), level=3)


_RESULT_MODULES = {
    "participantFlowModule": _participant_flow,
    "baselineCharacteristicsModule": _baseline,
    "outcomeMeasuresModule": _outcome_measures,
    "adverseEventsModule": _adverse_events,
}


def _results(section: dict) -> str:
    out = [render(section[key]) for key, render in _RESULT_MODULES.items() if section.get(key)]
    if section.get("moreInfoModule"):
        out.append(_section("More information", _fields(section["moreInfoModule"]), level=3))
    return _section("Results", "".join(out))


# --- study


def render_study(study: dict) -> str:
    """Render a ClinicalTrials.gov v2 study dict as Markdown."""
    protocol = study.get("protocolSection", {})
    derived = study.get("derivedSection", {})
    results = study.get("resultsSection", {})
    claimed: set[str] = set()

    def take(section: dict, prefix: str, key: str) -> dict:
        claimed.add(f"{prefix}.{key}")
        value = section.get(key)
        return value if isinstance(value, dict) else {}

    out = [_title(protocol.get("identificationModule", {}))]

    facts = [_section(h, _fields(take(protocol, "protocolSection", k)), level=3) for k, h in _KEY_FACT_MODULES]
    if "hasResults" in study:
        claimed.add("hasResults")
        facts.append(f"- **Has results:** {format_value(study['hasResults'])}\n\n")
    out.append(_section("Key facts", "".join(facts)))

    out.append(_description(take(protocol, "protocolSection", "descriptionModule")))
    for key, heading in _SIMPLE_PROTOCOL_SECTIONS:
        out.append(_section(heading, _fields(take(protocol, "protocolSection", key))))
    mesh = [
        _section(_label(k), _fields(take(derived, "derivedSection", k)), level=3)
        for k in ("conditionBrowseModule", "interventionBrowseModule")
    ]
    out.append(_section("MeSH terms", "".join(mesh)))
    out.append(_arms(take(protocol, "protocolSection", "armsInterventionsModule")))
    out.append(_outcomes(take(protocol, "protocolSection", "outcomesModule")))
    out.append(_eligibility(take(protocol, "protocolSection", "eligibilityModule")))
    out.append(_locations(take(protocol, "protocolSection", "contactsLocationsModule")))
    out.append(_section("References", _fields(take(protocol, "protocolSection", "referencesModule"))))
    out.append(
        _section(
            "Individual participant data sharing",
            _fields(take(protocol, "protocolSection", "ipdSharingStatementModule")),
        )
    )

    if results:
        claimed.update(f"resultsSection.{k}" for k in [*_RESULT_MODULES, "moreInfoModule"])
        out.append(_results(results))

    out.append(_other_fields(study, claimed))
    return re.sub(r"\n{3,}", "\n\n", "".join(out)).strip() + "\n"


def _other_fields(study: dict, claimed: set[str]) -> str:
    blocks = []
    for top_key, top_value in study.items():
        if top_key in claimed or _is_empty(top_value):
            continue
        if isinstance(top_value, dict):
            for key, value in top_value.items():
                path = f"{top_key}.{key}"
                if path in claimed or _is_empty(value):
                    continue
                body = _fields(value) if isinstance(value, dict) else _fields({key: value})
                blocks.append(_section(f"`{path}`", body, level=3))
        else:
            blocks.append(_section(f"`{top_key}`", _fields({top_key: top_value}), level=3))
    return _section("Other fields", "".join(blocks))
