"""
Scene-fit sticker pipeline — Phase 0: CSV validation.

Deliberately built and run before anything touches the network or the
model. Schema per SPEC.md:

    asset_id, photo_url, text

- asset_id: must be present and unique across the whole file (it's the
  traceability key embedded into every output PNG's metadata later —
  a missing or duplicate asset_id is a hard stop, not a warning).
- photo_url: must be present and be a syntactically valid http(s) URL.
  This module does NOT fetch the URL — that's Phase 1 (photo_fetch.py),
  a separate concern from validating the CSV itself. A URL can pass this
  check and still 404 later; that's a Phase 1 failure, not a Phase 0 one.
- text: only checked for presence. It's an address (per SPEC.md, not a
  name/message, and never enters generation), so there's no format to
  validate here beyond "something is there."

No dependency on any other module in this project. Makes no network or
model calls. Run standalone against the raw CSV before starting Phase 1.
"""

import csv
import sys
from collections import Counter
from urllib.parse import urlparse

import schema


def _is_valid_url(value):
    """Syntactic check only — scheme is http/https and a netloc exists.
    Does not attempt to reach the URL."""
    try:
        parsed = urlparse(value)
    except ValueError:
        return False
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def validate_csv(path):
    """
    Validate the pipeline CSV against the schema in SPEC.md.

    Returns a dict:
        {
            "valid": bool,               # True iff there are zero errors
            "row_count": int,            # data rows read (excludes header)
            "errors": [str, ...],        # blocking problems
            "warnings": [str, ...],      # non-blocking, worth a look
        }

    Row numbers in messages are 1-indexed against the data rows (header
    excluded), since that's what someone will actually count when they
    open the CSV in a spreadsheet tool and count from the first data row.
    """
    errors = []
    warnings = []
    rows = []

    try:
        with open(path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)

            # Resolve the file's real headers against the shared schema
            # (schema.py) rather than hardcoding column names here, so this
            # module and photo_fetch.py agree on one canonical vocabulary.
            _, missing_required = schema.map_fieldnames(reader.fieldnames)
            if missing_required:
                errors.append(
                    f"Missing required column(s) mapping to: {', '.join(missing_required)}. "
                    f"Found columns: {reader.fieldnames}"
                )
                return {"valid": False, "row_count": 0, "errors": errors, "warnings": warnings}

            # Store rows already normalized to canonical field names.
            for row in reader:
                rows.append(schema.normalize_row(row))
    except FileNotFoundError:
        errors.append(f"File not found: {path}")
        return {"valid": False, "row_count": 0, "errors": errors, "warnings": warnings}
    except UnicodeDecodeError as e:
        errors.append(f"File is not valid UTF-8: {e}")
        return {"valid": False, "row_count": 0, "errors": errors, "warnings": warnings}

    if not rows:
        errors.append("CSV has a header but no data rows.")
        return {"valid": False, "row_count": 0, "errors": errors, "warnings": warnings}

    # --- asset_id: presence + uniqueness ---
    asset_ids = [row.get("asset_id", "").strip() for row in rows]
    for i, aid in enumerate(asset_ids, start=1):
        if not aid:
            errors.append(f"Row {i}: missing asset_id.")

    counts = Counter(a for a in asset_ids if a)
    duplicates = [aid for aid, n in counts.items() if n > 1]
    if duplicates:
        errors.append(
            f"Duplicate asset_id value(s) found (must be unique): {', '.join(sorted(duplicates))}"
        )

    # --- photo_url: presence + syntactic validity ---
    for i, row in enumerate(rows, start=1):
        url = row.get("photo_url", "").strip()
        if not url:
            errors.append(f"Row {i} (asset_id={row.get('asset_id', '?')!r}): missing photo_url.")
        elif not _is_valid_url(url):
            errors.append(
                f"Row {i} (asset_id={row.get('asset_id', '?')!r}): photo_url does not look like "
                f"a valid http(s) URL: {url!r}"
            )

    # --- text: presence only (it's an address; format is out of scope here) ---
    # The text/address column is deliberately not in the current CSVs (added
    # later, per SPEC.md). Only check presence if the file actually maps a
    # text column — otherwise every row would falsely warn "empty text".
    if any("text" in row for row in rows):
        for i, row in enumerate(rows, start=1):
            text = row.get("text", "").strip()
            if not text:
                warnings.append(f"Row {i} (asset_id={row.get('asset_id', '?')!r}): empty text/address field.")

    return {
        "valid": len(errors) == 0,
        "row_count": len(rows),
        "errors": errors,
        "warnings": warnings,
    }


def _print_report(report, path):
    print(f"Validated: {path}")
    print(f"Data rows: {report['row_count']}")
    print(f"Result: {'PASS' if report['valid'] else 'FAIL'}")
    if report["errors"]:
        print(f"\nErrors ({len(report['errors'])}):")
        for e in report["errors"]:
            print(f"  - {e}")
    if report["warnings"]:
        print(f"\nWarnings ({len(report['warnings'])}):")
        for w in report["warnings"]:
            print(f"  - {w}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python csv_validate.py <path_to_csv>")
        sys.exit(1)

    report = validate_csv(sys.argv[1])
    _print_report(report, sys.argv[1])
    sys.exit(0 if report["valid"] else 1)
