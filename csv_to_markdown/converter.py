"""Convert the study metadata CSV into one self-contained markdown file per study."""

import argparse
import csv
import re
from pathlib import Path

# Each section becomes a heading so chunkers split on semantic boundaries.
SECTIONS: dict[str, list[str]] = {
    "Overview": [
        "STUDY_NUMBER", "ACRONYM", "SHORT_TITLE", "SCIENTIFIC_TITLE", "STUDY_PHASE",
        "STUDY_TYPE", "GLOBAL_STUDY_STATUS", "THERAPEUTIC_AREA", "STUDY_INDICATION",
    ],
    "Products": [
        "STUDIED_MEDICINAL_PRODUCT", "MOLECULE_NAMES", "GENERIC_NAMES", "PRODUCT_FAMILIES",
        "MOLECULE_TYPES", "RO_NUMBERS", "ROCHE_OR_NON_ROCHE_PRODUCTS", "IMP_NAMES",
        "PRODUCT_ROLES", "PRODUCT_DESIGNATIONS",
    ],
    "Management and Design": [
        "STUDY_MANAGEMENT_MODEL", "ACCOUNTABLE_PARTY", "EXECUTING_PARTY",
        "CO_DEVELOPMENT_PARTNER", "BLINDING", "EXTENSION_STUDY",
        "INCLUDES_PAEDIATRIC_SUBJECTS", "INVESTIGATIONAL_MEDICAL_DEVICE_INCLUDED",
        "IS_THERE_A_MEDICINAL_PRODUCTS",
    ],
}

# Fields rendered in the header/front matter rather than the body.
_HEADER_FIELDS = {"STUDY_NUMBER", "SHORT_TITLE"}


def _label(column: str) -> str:
    return column.replace("_", " ").capitalize()


def _clean(value: str | None) -> str:
    return (value or "").strip()


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", text).strip("_") or "unknown"


def row_to_markdown(row: dict[str, str]) -> str:
    """Render one study; every section repeats the study id so each chunk stands alone."""
    number = _clean(row.get("STUDY_NUMBER"))
    title = _clean(row.get("SHORT_TITLE"))
    acronym = _clean(row.get("ACRONYM"))

    heading = f"Study {number}" + (f" ({acronym})" if acronym else "")
    if title:
        heading += f": {title}"

    lines = [
        "---",
        f"study_number: {number}",
        f"phase: {_clean(row.get('STUDY_PHASE'))}",
        f"status: {_clean(row.get('GLOBAL_STUDY_STATUS'))}",
        f"therapeutic_area: {_clean(row.get('THERAPEUTIC_AREA'))}",
        "---",
        "",
        f"# {heading}",
    ]

    for section, columns in SECTIONS.items():
        items = []
        for col in columns:
            value = _clean(row.get(col))
            if not value or col in _HEADER_FIELDS:
                continue
            # Pipe-delimited multi-values read better as comma-separated text.
            value = ", ".join(p.strip() for p in value.split("|") if p.strip())
            items.append(f"- **{_label(col)}:** {value}")
        if items:
            lines += ["", f"## {section} (Study {number})", "", *items]

    known = {c for cols in SECTIONS.values() for c in cols} | _HEADER_FIELDS
    extras = [
        f"- **{_label(c)}:** {_clean(v)}"
        for c, v in row.items()
        if c and c not in known and _clean(v)
    ]
    if extras:
        lines += ["", f"## Additional Details (Study {number})", "", *extras]

    return "\n".join(lines) + "\n"


def convert(csv_path: Path, out_dir: Path) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    count = 0
    with csv_path.open(newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            number = _clean(row.get("STUDY_NUMBER"))
            if not number:
                continue
            (out_dir / f"{_slug(number)}.md").write_text(row_to_markdown(row), encoding="utf-8")
            count += 1
    return count


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_path", type=Path)
    parser.add_argument("out_dir", type=Path, nargs="?", default=Path(__file__).parent / "markdown")
    args = parser.parse_args()
    print(f"Wrote {convert(args.csv_path, args.out_dir)} files to {args.out_dir}")


if __name__ == "__main__":
    main()
