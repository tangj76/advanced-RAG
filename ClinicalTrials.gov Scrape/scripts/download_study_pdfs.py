"""Download posted study PDFs from a saved ClinicalTrials.gov study export."""

import argparse
import time
from pathlib import Path

import requests

if __package__:
    from .study_documents import STUDIES_ENDPOINT, create_session, download_documents, extract_documents, load_studies, validate_nct_id
    from .study_paths import DOCUMENTS_DIR, STUDIES_JSON
else:
    from study_documents import STUDIES_ENDPOINT, create_session, download_documents, extract_documents, load_studies, validate_nct_id
    from study_paths import DOCUMENTS_DIR, STUDIES_JSON


DEFAULT_NCT_IDS_FILE = Path(__file__).resolve().parents[1] / "selected_nct_ids.txt"


def download_study_pdfs(studies, output_dir, session, delay=0.5, dry_run=False):
    downloaded = skipped = planned = errors = 0
    for nct_id, study in studies.items():
        try:
            documents = extract_documents(nct_id, study)
        except (ValueError, TypeError, AttributeError) as error:
            print(f"Error reading documents for {nct_id}: {error}")
            errors += 1
            continue
        for document in documents:
            if not document["filename"].lower().endswith(".pdf"):
                continue
            inventory = {"documents": [document]}
            item = download_documents(inventory, output_dir, protocols_only=False)[0]
            if item["path"].exists():
                print(f"Skipped existing: {item['path']}")
                skipped += 1
                continue
            if dry_run:
                print(f"Would download: {item['url']} -> {item['path']}")
                planned += 1
                continue
            if downloaded + errors:
                time.sleep(delay)
            try:
                download_documents(inventory, output_dir, protocols_only=False, execute=True, session=session)
                print(f"Downloaded: {item['path']}")
                downloaded += 1
            except (requests.RequestException, OSError) as error:
                print(f"Error downloading {item['url']}: {error}")
                errors += 1
    print(f"Downloaded: {downloaded}; skipped: {skipped}; planned: {planned}; errors: {errors}.")
    return 1 if errors else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=STUDIES_JSON, help="Saved study JSON array")
    parser.add_argument("--output-dir", type=Path, default=DOCUMENTS_DIR,
                        help="Output directory; PDFs are saved under files/NCT_ID/")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--nct-id", action="append", help="Restrict to an NCT ID; repeat to select more")
    selection.add_argument("--nct-ids-file", type=Path, help="File containing one NCT ID per line")
    selection.add_argument("--all", action="store_true", help="Download PDFs for all saved studies")
    parser.add_argument("--delay", type=float, default=0.5, help="Seconds between download requests")
    parser.add_argument("--dry-run", action="store_true", help="List downloads without requesting PDFs")
    args = parser.parse_args(argv)
    if args.delay < 0:
        parser.error("--delay must be nonnegative")
    try:
        studies = load_studies(args.input)
    except (OSError, ValueError, TypeError, AttributeError) as error:
        parser.exit(1, f"Could not load study JSON: {error}\n")
    if not args.all:
        if args.nct_id:
            requested = list(dict.fromkeys(args.nct_id))
        else:
            path = args.nct_ids_file or DEFAULT_NCT_IDS_FILE
            try:
                requested = list(dict.fromkeys(line.strip() for line in path.read_text(encoding="utf-8-sig").splitlines()
                                               if line.strip()))
            except OSError as error:
                parser.exit(1, f"Could not load NCT ID list: {error}\n")
        if not requested:
            parser.error("The NCT ID list is empty")
        try:
            for nct_id in requested:
                validate_nct_id(nct_id)
        except ValueError as error:
            parser.error(str(error))
    with create_session() as session:
        if not args.all:
            for nct_id in requested:
                if nct_id not in studies:
                    try:
                        response = session.get(f"{STUDIES_ENDPOINT}/{nct_id}",
                                               params={"format": "json", "fields": "DocumentSection"}, timeout=30)
                        response.raise_for_status()
                        study = response.json()
                        if not isinstance(study, dict):
                            raise ValueError("API response must be a JSON object")
                        studies[nct_id] = study
                    except (requests.RequestException, ValueError) as error:
                        parser.exit(1, f"Could not load document metadata for {nct_id}: {error}\n")
            studies = {nct_id: studies[nct_id] for nct_id in requested}
        return download_study_pdfs(studies, args.output_dir, session, args.delay, args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())